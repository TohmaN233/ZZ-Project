"""Playable Combo acceptance boards. Every scripted step goes through the real engine."""

import random

import pytest

from zz.ai_registry import resolve_battle_policy
from zz.decks import CARD_REGISTRY
from zz.engine import Engine
from zz.enums import AreaType, Color, Side, Step
from zz.model import CardInstance, GameState, Player


def board():
    players = [Player("Self", Side.P1, life=5), Player("Rival", Side.P2, life=5)]
    e = Engine(GameState(players, turn=4, step=Step.MAIN), random.Random(12))
    e.state.engine = e
    e.set_policies(*(resolve_battle_policy("easy", seed=i).policy for i in range(2)))
    return e


def add(e, card_id, zone="hand", seat=0):
    owner = e.state.players[seat]
    u = CardInstance(CARD_REGISTRY[card_id], owner, area=AreaType[zone.upper()],
                     iid=e.state.allocate_iid(), summoning_sickness=False)
    getattr(owner, zone).append(u)
    if zone in ("base", "field"):
        e.state.present_at_turn_start.add(u.iid)
    return u


@pytest.mark.parametrize("pack", ["EX04", "EX04c"])
def test_searched_mask_remains_playable_during_combo_search(pack):
    e = board()
    for _ in range(4):
        add(e, "yellow_00_01_00_00", "base")
    search = add(e, f"yellow_03_01_{pack}_01")
    other = add(e, f"yellow_03_01_{pack}_00")
    picked = add(e, other.card.id, "deck")
    e.play_card(search)
    assert picked in e.state.active.hand
    assert e.effective_cost(picked.owner, picked) == {Color.YELLOW: 1}
    sim = e.clone_for_simulation()
    p = sim.state.active
    copy = sim._find(p.hand, picked.iid)
    assert sim.effective_cost(p, copy) == {Color.YELLOW: 1}
    assert sim.effective_cost(p, sim._find(p.hand, other.iid)) == other.card.cost
    sim.play_card(copy)
    assert copy in p.field and picked in e.state.active.hand
    e._fire_turn_end_hooks()
    assert e.effective_cost(picked.owner, picked) == picked.card.cost


def competitor(e, seed=0, **options):
    from dataclasses import replace

    policy = resolve_battle_policy("deep", seed=seed).policy
    if options:
        policy.combo = replace(policy.combo, **options)
    e.set_policies(policy, e._policies[1])
    return policy


def core_board(green=3):
    e = board()
    for seat in range(2):
        for _ in range(9):
            add(e, "green_00_01_00_00", "deck", seat)
    for _ in range(green):
        add(e, "green_00_01_00_00", "base")
    bird = add(e, "green_10_01_EX03_00", "field")
    setup = add(e, "green_03_01_EX03_01")
    e.state.opponent.life = 6
    return e, bird, setup


def finish(e, policy, attacker):
    from zz.engine import GameOver

    action = policy.choose(e)
    assert action.kind == "attack" and action.payload["attacker_iid"] == attacker.iid
    with pytest.raises(GameOver) as exc:
        e.apply(action)
    assert exc.value.winner is e.state.active


def test_ex03_create_and_spend_core_for_two_real_attacks():
    from zz.ex03_helpers import CORE_ID

    e, bird, setup = core_board()
    p = e.state.active
    policy = competitor(e)
    rng = e.rng.getstate()
    opening = policy.choose(e)
    assert opening.kind == "play_card" and opening.payload["iid"] == setup.iid
    assert e.rng.getstate() == rng and len(p.deck) == 9 and len(p.base) == 3
    e.apply(opening)
    core = next(c for c in p.base if c.card.id == CORE_ID)
    assert core.rested and len(p.deck) == 8
    # The drawn card is revealed only now. The next decision must still work.
    hit = policy.choose(e)
    assert hit.kind == "attack" and hit.payload["attacker_iid"] == bird.iid
    e.apply(hit)
    assert core not in p.base and core not in p.trash
    assert not bird.rested and e.state.opponent.life == 3
    finish(e, policy, bird)


@pytest.mark.parametrize("condition", ["no_mana", "no_core", "blocked", "prevent_damage"])
def test_no_false_continuous_lethal(condition):
    e, bird, _ = core_board(2 if condition == "no_mana" else 4)
    if condition == "no_core":
        e.state.active.hand.clear()
    if condition == "blocked":
        add(e, bird.card.id, "field", 1)
    if condition == "prevent_damage":
        e.prevent_player_damage(e.state.opponent, 2)
    lines = []
    policy = competitor(e, observe=lambda a, e, line, old: lines.append(line))
    action = policy.choose(e)
    assert not any(line.win for line in lines)
    if condition in ("no_mana", "no_core"):
        assert action.kind == "attack"
        e.apply(action)
        assert bird.rested and e.state.opponent.life == 3


def test_advice_and_real_player_choices_execute_the_core_line(tmp_path):
    from zz.ex03_helpers import CORE_ID
    from zz.web.debug_tools import setup_debug_fixed_board
    from zz.web.session import GameSession

    session = GameSession(
        seed=13545, mode="god", ai_data_root=tmp_path, opponent_ai_difficulty="deep",
        player_force_ids=["force_sho", "force_chi"], opponent_force_ids=["force_sho", "force_chi"],
    )
    e = session.engine
    p, q = e.state.players
    for owner in (p, q):
        owner.base.clear()
        owner.field.clear()
        owner.hand.clear()
        owner.mulligan_done = True
    e.state.turn = 4
    for _ in range(4):
        add(e, "green_00_01_00_00", "base")
    bird = add(e, "green_10_01_EX03_00", "field")
    setup = add(e, "green_03_01_EX03_01")
    q.life = 6
    setup_debug_fixed_board(session, active_side="P1", control_both=True, preserve_board=True, step="main")
    e.state.present_at_turn_start.add(bird.iid)
    session._prompt_main_action()
    advisor = session._advice_policy_for_player(p)
    assert advisor.policy.combo.gate is not None
    actions, costs = [], []
    for _ in range(16):
        if session._game_over:
            break
        advice = session.advice()
        assert advice["available"] and session.advice() == advice
        key = advice["optionId"]
        chosen = session._options[key]
        if session.prompt["kind"] == "main_action":
            actions.append(chosen.payload.get("iid", chosen.payload.get("attacker_iid")))
        if session.prompt.get("choiceKind") == "ally_base":
            costs.append(chosen.card.id)
        result = session.choose(session.prompt["id"], key)
        assert not result.get("error")
    assert actions == [setup.iid, bird.iid, bird.iid] and costs == [CORE_ID]
    assert session._game_over["winner"] == p.name


def removal_board(mana=6, base="red_00_00_04_02", bp=700):
    e = board()
    for _ in range(mana):
        add(e, base, "base")
    target = add(e, "purple_05_01_03_02", "field", 1)
    target.bp_mod = bp - target.card.bp
    attacker = add(e, "red_05_01_EX04c_00", "field")
    e.state.opponent.life = 2
    return e, attacker, target


def test_two_spells_remove_one_blocker_before_the_attack():
    e, attacker, target = removal_board()
    cards = set()
    for key in ("red_04_02_04_00", "red_02_03_00_01"):
        solo, _, blocker = removal_board()
        add(solo, key)
        solo.apply(next(m for m in solo.legal_actions() if m.kind == "play_card"))
        assert blocker in solo.state.opponent.field and 0 < solo.effective_bp(blocker) < 700
        cards.add(add(e, key).iid)
    policy = competitor(e)
    for remaining in (1, 0):
        choice = policy.choose(e)
        assert choice.kind == "play_card"
        cards.remove(choice.payload["iid"])
        e.apply(choice)
        assert (target in e.state.opponent.field) == bool(remaining)
        if remaining:
            assert 0 < e.effective_bp(target) < 700
    assert not cards and target in e.state.opponent.trash
    finish(e, policy, attacker)


@pytest.mark.parametrize("setup,follow,lethal,commit", [
    (0.2, -0.1, False, False),
    (-0.2, 0.1, False, False),
    (0.2, 0.1, False, True),
    (0.2, -0.1, True, True),
])
def test_only_commit_a_nonlethal_second_spell_when_both_comparisons_favor_it(setup, follow, lethal, commit):
    e, attacker, target = removal_board()
    if not lethal:
        e.state.opponent.life = 6
    add(e, "red_04_02_04_00")
    add(e, "red_02_03_00_01")
    # Isolate the two estimated rewards while keeping the real search, value
    # model, legal moves and spell resolution. High can still act independently.
    credited = []
    gate = (((0.0,) * 28, setup), ((0.0,) * 28, follow))
    policy = competitor(e, seed=12, gate=gate, observe=lambda a, e, line, old: credited.append(line))
    first = policy.choose(e)
    assert first in e.legal_actions()
    assert bool(credited) == commit
    if commit:
        assert credited[0].win == lethal
        e.apply(first)
        e.apply(policy.choose(e))
        assert target in e.state.opponent.trash
        if lethal:
            finish(e, policy, attacker)


def test_interrupt_removes_target_and_cancels_second_spell():
    e, attacker, target = removal_board()
    add(e, "red_04_02_04_00")
    add(e, "red_02_03_00_01")
    policy = competitor(e)
    e.apply(policy.choose(e))
    assert target in e.state.opponent.field and len(e.state.active.hand) == 1
    e.destroy_target(target, source=attacker)
    assert target not in e.state.opponent.field
    finish(e, policy, attacker)
    assert len(e.state.active.hand) == 1


def test_setup_fills_last_slot_but_standalone_removal_needs_no_replacement():
    # Training seed 45111382. The two summons must use different payment
    # and field choices even though their printed effects are identical.
    e, attacker, target = removal_board(bp=400)
    for _ in range(3):
        add(e, "red_01_01_04_00", "field").rested = True
    goblins = {add(e, "colorless_03_02_01r_00").iid for _ in range(2)}
    policy = competitor(e)
    first = policy.choose(e)
    assert first.kind == "play_card" and "replace_field_iid" not in first.payload
    goblins.remove(first.payload["iid"])
    e.apply(first)
    assert e.effective_bp(target) == 200 and len(e.state.active.field) == 5
    second = policy.choose(e)
    assert second.kind == "play_card" and second.payload["iid"] in goblins
    assert second.payload["replace_field_iid"] != attacker.iid
    e.apply(second)
    assert target in e.state.opponent.trash and len(e.state.active.field) == 5
    finish(e, policy, attacker)


def test_pc04_ambush_stays_free_on_nested_simulation_only_for_the_searched_copy():
    e = board()
    p = e.state.active
    for _ in range(6):
        add(e, "green_00_01_00_00", "base")
    original = add(e, "green_01_02_04_00")
    found = add(e, original.card.id, "deck")
    e.play_card(add(e, "green_06_01_04_01"))
    assert found in p.hand and e.effective_cost(p, found) == {}
    sim = e.clone_for_simulation().clone_for_simulation()
    owner = sim.state.active
    copy = sim._find(owner.hand, found.iid)
    assert sim.effective_cost(owner, copy) == {}
    assert sim.effective_cost(owner, sim._find(owner.hand, original.iid)) == original.card.cost
    sim.play_card(copy)
    assert found in p.hand
    add(e, original.card.id, "deck", 1)
    e.end_turn()
    assert e.effective_cost(p, found) == found.card.cost


@pytest.mark.parametrize("pack", ["EX02", "02c"])
def test_attack_discount_reserves_one_colored_mana_for_the_finishing_summon(pack):
    e = board()
    p, q = e.state.players
    p.movement_right_count = 1
    setup = add(e, f"red_06_02_{pack}_01", "field")
    payoff = add(e, f"red_07_02_{pack}_02")
    mana = add(e, f"red_00_01_{pack}_02", "base")
    q.life = 4
    policy = competitor(e, seed=12)
    assert not any(a.kind == "play_card" for a in e.legal_actions())
    move = policy.choose(e)
    assert move.kind == "attack" and move.payload["attacker_iid"] == setup.iid
    e.apply(move)
    assert e.effective_cost(p, payoff) == {Color.RED: 1}
    summon = policy.choose(e)
    assert summon.kind == "play_card" and summon.payload["iid"] == payoff.iid
    e.apply(summon)
    assert mana.rested and payoff in p.field
    finish(e, policy, payoff)


@pytest.mark.parametrize("pack", ["EX04", "EX04c"])
@pytest.mark.parametrize("reverse", [False, True])
def test_damage_morph_chooses_a_real_second_attack_from_the_legal_search_window(pack, reverse):
    e = board()
    p, q = e.state.players
    for _ in range(9):
        add(e, "green_00_01_00_00", "base")
    start = add(e, f"green_02_01_{pack}_00", "field")
    ready = add(e, f"green_05_01_{pack}_00", "deck")
    for number, suffix in [("07", "00"), ("03", "00"), ("03", "01"), ("04", "00"), ("09", "00")]:
        add(e, f"green_{number}_01_{pack}_{suffix}", "deck")
    if reverse:
        p.deck.reverse()
    q.life = 3
    policy = competitor(e)
    first = policy.choose(e)
    assert first.kind == "attack" and first.payload["attacker_iid"] == start.iid
    e.apply(first)
    assert q.life == 2 and start in p.deck
    assert ready in p.field and not ready.rested
    assert e.ex04_morph_count_this_turn(p) == 1
    finish(e, policy, ready)


def test_lone_refresh_opens_the_lethal_attack_and_uses_the_right_target():
    e = board()
    for _ in range(3):
        add(e, "yellow_00_01_00_00", "base")
    hitter = add(e, "red_05_01_EX04c_00", "field")
    enemy = add(e, "green_10_01_EX03_00", "field", 1)
    hitter.rested = enemy.rested = True
    refresh = add(e, "yellow_03_03_01_00")
    e.state.opponent.life = 2
    assert not any(a.kind == "attack" for a in e.legal_actions())
    policy = competitor(e)
    m = policy.choose(e)
    assert m.kind == "play_card" and m.payload["iid"] == refresh.iid
    e.apply(m)
    assert not hitter.rested and enemy.rested
    finish(e, policy, hitter)


@pytest.mark.parametrize("red", [True, False])
def test_movement_unlocks_removal_and_face_attack_only_with_the_right_color(red):
    e, attacker, target = removal_board(3, "red_00_00_04_02" if red else "green_00_01_00_00", 400)
    e.state.active.movement_right_count = 1
    spell = add(e, "red_04_02_04_00")
    small = add(e, "red_03_02_01_03", "field")
    small.dp_mod = -1
    assert not any(a.kind == "play_card" for a in e.legal_actions())
    lines = []
    policy = competitor(e, observe=lambda a, e, line, old: lines.append(line))
    choice = policy.choose(e)
    if not red:
        assert not any(line.reason == "unlock" for line in lines)
        return
    assert choice.kind == "move_card" and choice.payload["iid"] == small.iid
    e.apply(choice)
    assert small in e.state.active.base
    cast = policy.choose(e)
    assert cast.kind == "play_card" and cast.payload["iid"] == spell.iid
    e.apply(cast)
    assert target in e.state.opponent.trash
    finish(e, policy, attacker)


@pytest.mark.parametrize("has_blocker", [False, True])
def test_zero_dp_force_block_must_find_an_actual_blocker(monkeypatch, has_blocker):
    # Development 44910677. The allied Hunter listener queues even on an
    # empty board. An actual forced battle with a smaller target is useful.
    e = board()
    source = add(e, "white_03_01_03_01", "field")
    source.rested = True
    unit = add(e, "white_01_01_04_01", "field")
    unit.bp_mod = 500 - unit.card.bp
    assert e.effective_dp(unit) == 0
    if has_blocker:
        target = add(e, "purple_05_01_03_02", "field", 1)
        target.bp_mod = 100 - target.card.bp
    policy = competitor(e)
    policy.bind_deck(0, {source.card.id: 1, unit.card.id: 1}, ())
    select = policy.policy._select

    def prefer_attack(items):
        return next((a for a, _ in items if getattr(a, "kind", None) == "attack"), select(items))

    monkeypatch.setattr(policy.policy, "_select", prefer_attack)
    move = policy.choose(e)
    if has_blocker:
        assert move.kind == "attack"
        e.apply(move)
        assert target in e.state.opponent.trash and unit in e.state.active.field
    else:
        assert move.kind == "end_turn" and not unit.rested


@pytest.mark.parametrize("defense", ["minotauros", "none", "one_shot", "timed"])
def test_battle_only_dp_needs_damage_or_spending_a_shield(monkeypatch, defense):
    from zz.forces import F_MINOTAUROS, F_PHOENIX
    from zz.model import ForceInstance

    e = board()
    q = e.state.opponent
    force = F_MINOTAUROS if defense == "minotauros" else F_PHOENIX
    e.install_forces(q, [ForceInstance(force, q, 2)])
    q.life = 5
    attacker = add(e, "red_01_01_03_00", "field")
    add(e, "red_00_00_03_00", "base")
    if defense == "one_shot":
        e.prevent_next_player_life_damage(q)
    elif defense == "timed":
        e.prevent_player_damage(q, 1)
    assert e.effective_dp(attacker) == 0
    policy = competitor(e)
    policy.bind_deck(0, {attacker.card.id: 1, "red_00_00_03_00": 1}, ())
    select = policy.policy._select

    def prefer_attack(items):
        return next((m for m, _ in items if getattr(m, "kind", None) == "attack"), select(items))

    monkeypatch.setattr(policy.policy, "_select", prefer_attack)
    move = policy.choose(e)
    assert not attacker.rested and q.life == 5
    if defense in ("minotauros", "timed"):
        assert move.kind == "end_turn"
    else:
        assert move.kind == "attack"
        e.apply(move)
        assert q.life == (4 if defense == "none" else 5)
        assert q.side.name not in e._next_player_life_damage_prevention


@pytest.mark.parametrize("guards", [1, 2])
def test_megaton_hammer_needs_an_attack_that_survives_combat_filter(guards):
    # Development 44910836. A lone 900 BP blocker can be weakened to 300.
    # The second 900 BP blocker still beats every relevant attack.
    from zz.forces import ALL_FORCES
    from zz.model import ForceInstance

    e = board()
    e.state.turn = 6
    q = e.state.opponent
    e.install_forces(q, [ForceInstance(ALL_FORCES[k], q, 2) for k in ("force_rin", "force_so2")])
    q.life = 6
    add(e, "green_04_01_EX03_00", "deck")
    for _ in range(5):
        add(e, "red_00_00_04_04", "base")
    for i, (card, bp, dp) in enumerate((
        ("red_08_01_04_00", 1100, 3), ("red_05_01_03_00", 700, 2),
        ("red_01_01_04_00", 200, 1), ("green_02_01_04_00", 200, 1),
    )):
        u = add(e, card, "field")
        u.rested = i == 0
        u.summoning_sickness = i > 1
        u.bp_mod += bp - e.effective_bp(u)
        u.dp_mod += dp - e.effective_dp(u)
    for i in range(guards):
        guard = add(e, "yellow_04_02_02r_01", "field", 1)
        guard.summoning_sickness = i == 1
        guard.bp_mod += 900 - e.effective_bp(guard)
    spell = add(e, "red_04_03_01_00")
    policy = competitor(e, seed=44910838)
    move = policy.choose(e)
    if guards == 2:
        assert move.kind == "end_turn" and spell in e.state.active.hand
        assert all(not c.rested for c in e.state.active.base)
    else:
        assert move.kind == "play_card" and move.payload["iid"] == spell.iid
        e.apply(move)
        assert e.effective_bp(guard) == 300 and policy.choose(e).kind == "attack"
