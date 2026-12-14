"""Real Engine decisions for attacks and spell timing."""

import random

import pytest

from zz.ai_registry import resolve_battle_policy
from zz.curve2.tactics import candidates
from zz.decks import CARD_REGISTRY
from zz.engine import Engine
from zz.enums import AreaType, AttackTargetKind, Side, Step
from zz.forces import F_CHIRON, F_PHOENIX
from zz.model import CardInstance, ForceInstance, GameState, Player

CHAMELEON = "red_01_00_04_00"
SAGITTA = "red_04_02_04_00"
GRAVITY = "red_02_03_00_01"
ANDROS = "purple_05_01_03_02"
NOVA = "red_08_01_04_00"
DUSKURSE = "colorless_08_02_01_02"
DATA_ANALYSIS = "white_07_02_03_00"
WHITE_MANA = "white_00_01_02_00"


def table(mana=0):
    players = [Player("AI", Side.P1, life=5), Player("Rival", Side.P2, life=5)]
    engine = Engine(GameState(players, turn=9, step=Step.MAIN), random.Random(11))
    engine.state.engine = engine
    policy = resolve_battle_policy("deep", seed=1250803735).policy
    engine.set_policies(policy, resolve_battle_policy("easy", seed=100).policy)
    for _ in range(mana):
        add(engine, 0, "red_00_00_04_02", "base")
    return engine, policy


def add(engine, side, card_id, zone="field", *, bp=None, rested=False):
    player = engine.state.players[side]
    unit = CardInstance(
        CARD_REGISTRY[card_id],
        player,
        area=AreaType[zone.upper()],
        rested=rested,
        summoning_sickness=False,
    )
    getattr(player, zone).append(unit)
    if bp is not None:
        unit.bp_mod = bp - unit.card.bp
    if zone == "field":
        engine.state.present_at_turn_start.add(unit.iid)
    return unit


def choices(engine, policy):
    # Test the candidate pool independently of the actor's learned ranking.
    policy.bind_deck(0, {CHAMELEON: 1}, ())
    with policy.view(engine, "choose"):
        return candidates(policy.policy, engine, engine.legal_actions())


def test_no_empty_attack_even_when_model_prefers_attacking(monkeypatch):
    engine, policy = table()
    add(engine, 0, CHAMELEON)
    add(engine, 0, "red_00_01_04_00")
    add(engine, 0, NOVA, rested=True)
    assert sum(a.kind == "attack" for a in engine.legal_actions()) == 2
    monkeypatch.setattr(policy.policy, "_select", lambda items: items[0][0])
    assert policy.choose(engine).kind == "end_turn"
    assert all(not c.rested for c in engine.state.active.field[:2])


def test_zero_dp_can_trigger_on_player_but_not_force():
    engine, policy = table()
    rival = engine.state.opponent
    engine.install_forces(rival, [ForceInstance(F_PHOENIX, rival, 2)])
    attacker = add(engine, 0, "red_01_01_03_00")
    targets = engine.legal_attack_targets(attacker)
    assert len(targets) == 2 and engine.effective_dp(attacker) == 0
    assert not any(a.kind == "attack" for a in choices(engine, policy))
    add(engine, 0, "red_00_00_03_00", "base")
    assert any(a.kind == "attack" for a in choices(engine, policy))
    assert policy.choose_attack_target(engine, attacker, targets).kind is AttackTargetKind.PLAYER
    assert not engine.triggers.has_pending() and not attacker.rested


def test_zero_dp_preserves_mill_and_forced_battles():
    engine, policy = table()
    mill = add(engine, 0, "blue_08_01_04_01")
    forced = add(engine, 0, CHAMELEON)
    forced.flags.add("must_be_blocked")
    add(engine, 1, ANDROS, bp=100)
    assert {a.payload["attacker_iid"] for a in choices(engine, policy) if a.kind == "attack"} == {
        mill.iid,
        forced.iid,
    }


def test_sagitta_uses_current_bp_and_does_not_spend_after_last_attack():
    engine, policy = table(mana=4)
    spell = add(engine, 0, SAGITTA, "hand")
    add(engine, 0, NOVA, bp=1200, rested=True)
    target = add(engine, 1, ANDROS, bp=700)
    assert target.card.bp == 500 and engine.effective_bp(target) == 700
    assert any(a.kind == "play_card" for a in engine.legal_actions())
    assert policy.choose(engine).kind == "end_turn"
    assert spell in engine.state.active.hand and engine.effective_bp(target) == 700
    assert all(not c.rested for c in engine.state.active.base)


def test_two_clauses_can_stack_for_a_real_kill():
    engine, policy = table(mana=4)
    add(engine, 0, SAGITTA, "hand")
    survivor = add(engine, 1, ANDROS, bp=700)
    victim = add(engine, 1, ANDROS)
    move = policy.choose(engine)
    assert move.kind == "play_card"
    engine.apply(move)
    assert victim in engine.state.opponent.trash
    assert engine.effective_bp(survivor) == 700


@pytest.mark.parametrize("bp,worthwhile", [(100, False), (400, True), (800, False)])
def test_shrink_only_if_it_changes_a_real_battle(bp, worthwhile):
    engine, policy = table(mana=4)
    add(engine, 0, SAGITTA, "hand")
    add(engine, 1, ANDROS, bp=700)
    attacker = add(engine, 0, DUSKURSE, bp=bp)
    assert any(a.kind == "play_card" for a in choices(engine, policy)) is worthwhile
    engine._flash_ctx = ("attack", attacker, engine.legal_attack_targets(attacker)[0])
    attacker.rested = True
    legal = engine.legal_flash_actions(engine.state.active)
    assert (policy.choose_flash(engine, legal).kind == "play_card") is worthwhile


@pytest.mark.parametrize("mana,can_chain", [(4, False), (6, True)])
def test_combo_must_be_affordable_after_first_spell(mana, can_chain):
    engine, policy = table(mana)
    add(engine, 0, SAGITTA, "hand")
    add(engine, 0, GRAVITY, "hand")
    enemy = add(engine, 1, ANDROS, bp=700)
    assert sum(a.kind == "play_card" for a in engine.legal_actions()) == 2
    if not can_chain:
        assert policy.choose(engine).kind == "end_turn"
        return
    for _ in range(2):
        move = policy.choose(engine)
        assert move.kind == "play_card"
        engine.apply(move)
    assert enemy in engine.state.opponent.trash


def test_attack_threshold_payoff_and_permanent_effects_survive():
    engine, policy = table(mana=5)
    spell = add(engine, 0, SAGITTA, "hand")
    nova = add(engine, 0, NOVA)
    add(engine, 1, ANDROS, bp=700, rested=True)
    assert any(a.payload.get("iid") == spell.iid for a in choices(engine, policy))
    nova.rested = True
    assert not any(a.payload.get("iid") == spell.iid for a in choices(engine, policy))
    permanent = add(engine, 0, "red_05_03_01r_00", "hand")
    assert any(a.payload.get("iid") == permanent.iid for a in choices(engine, policy))


def test_opponent_turn_flash_stays_available():
    engine, policy = table(mana=4)
    add(engine, 0, SAGITTA, "hand")
    add(engine, 1, ANDROS, bp=700)
    engine.state.active_idx = 1
    legal = engine.legal_flash_actions(engine.state.players[0])
    policy.bind_deck(0, {SAGITTA: 1}, ())
    assert len(legal) == 2
    assert candidates(policy.policy, engine, legal, flash=True) == legal


def test_no_setup_when_actor_would_pass_even_after_weakening(monkeypatch):
    engine, policy = table(mana=4)
    add(engine, 0, SAGITTA, "hand")
    add(engine, 0, DUSKURSE, bp=200)
    add(engine, 1, ANDROS, bp=700)

    def pass_after_spell(self, sim, legal):
        assert sim is not engine
        assert sim.effective_bp(sim.state.opponent.field[0]) == 200
        return next(a for a in legal if a.kind == "end_turn")

    monkeypatch.setattr(type(policy.policy), "_choose", pass_after_spell)
    assert not any(a.kind == "play_card" for a in choices(engine, policy))


def test_do_not_spend_two_spells_when_one_is_enough():
    engine, policy = table(mana=9)
    add(engine, 0, SAGITTA, "hand")
    hammer = add(engine, 0, "red_04_03_01_00", "hand")
    add(engine, 1, ANDROS, bp=600)
    assert [a.payload["iid"] for a in choices(engine, policy) if a.kind == "play_card"] == [hammer.iid]


def test_no_suppression_of_a_card_that_generates_the_next_spell():
    engine, policy = table(mana=3)
    spell = add(engine, 0, "red_03_02_04_00", "hand")
    add(engine, 1, ANDROS, bp=700)
    add(engine, 1, ANDROS, bp=700)
    assert any(a.payload.get("iid") == spell.iid for a in choices(engine, policy))


def test_empty_field_attack_flash_saves_removals_and_attacker():
    engine, policy = table()
    own = engine.state.active
    engine.install_forces(own, [ForceInstance(F_CHIRON, own, 2), ForceInstance(F_PHOENIX, own, 2)])
    for _ in range(6):
        add(engine, 0, WHITE_MANA, "base")
    attacker = add(engine, 0, "white_05_01_03_01")
    engine._flash_ctx = ("attack", attacker, engine.legal_attack_targets(attacker)[0])
    attacker.rested = True
    # Ex-Cannon and Data Analysis have no targets. Beam Smasher can only kill our own attacker.
    for cid in ("white_06_03_02_00", "white_03_03_00_00", DATA_ANALYSIS):
        add(engine, 0, cid, "hand")
    legal = engine.legal_flash_actions(own)
    assert len(legal) == 4 and sum(engine.effective_cost(own, own.hand[-1]).values()) == 5
    assert policy.choose_flash(engine, legal).kind == "flash_pass"
    with policy.view(engine, "choose_flash"):
        assert [a.kind for a in candidates(policy.policy, engine, legal, flash=True)] == ["flash_pass"]
    assert len(own.hand) == 3 and own.field == [attacker] and not any(c.rested for c in own.base)
    assert engine.legal_flash_actions(own) == legal


@pytest.mark.parametrize(
    "target_id,keep",
    [(None, False), ("green_04_02_01_00", False), ("white_08_02_01_01", False), (ANDROS, True)],
)
def test_data_analysis_checks_cost_and_protection_in_main_and_defensive_flash(target_id, keep):
    engine, policy = table()
    for _ in range(7):
        add(engine, 0, WHITE_MANA, "base")
    spell = add(engine, 0, DATA_ANALYSIS, "hand")
    if target_id:
        add(engine, 1, target_id)
    assert any(a.kind == "play_card" for a in engine.legal_actions())
    assert any(a.kind == "play_card" for a in choices(engine, policy)) is keep
    engine.state.active_idx = 1
    legal = engine.legal_flash_actions(spell.owner)
    assert len(legal) == 2
    with policy.view(engine, "choose_flash"):
        options = candidates(policy.policy, engine, legal, flash=True)
    assert any(a.kind == "play_card" for a in options) is keep
    if not keep:
        assert policy.choose_flash(engine, legal).kind == "flash_pass"
    else:
        matching = add(engine, 1, ANDROS, "deck")
        other = add(engine, 1, NOVA, "deck")
        engine.apply_flash_action(spell.owner, next(a for a in options if a.kind == "play_card"))
        assert not engine.state.active.field and engine.state.active.deck == [other]
        assert matching in engine.state.active.removed


def test_empty_board_keeps_real_cast_damage():
    engine, policy = table()
    for _ in range(7):
        add(engine, 0, WHITE_MANA, "base")
    add(engine, 0, "blue_08_01_04_00")
    spell = add(engine, 0, DATA_ANALYSIS, "hand")
    action = next(a for a in choices(engine, policy) if a.payload.get("iid") == spell.iid)
    assert engine.state.opponent.life == 5
    engine.apply(action)
    assert engine.state.opponent.life == 4


def test_missing_minion_does_not_cancel_a_separate_force_effect():
    engine, policy = table()
    for _ in range(3):
        add(engine, 0, "green_00_01_00_00", "base")
    rival = engine.state.opponent
    spell = add(engine, 0, "green_03_03_01r_00", "hand")
    assert not any(a.kind == "play_card" for a in choices(engine, policy))
    engine.install_forces(rival, [ForceInstance(F_PHOENIX, rival, 2)])
    action = next(a for a in choices(engine, policy) if a.payload.get("iid") == spell.iid)
    assert not rival.forces[0].rested
    engine.apply(action)
    assert rival.forces[0].rested


def test_removal_does_not_count_readying_an_enemy_as_a_payoff():
    engine, policy = table()
    for _ in range(5):
        add(engine, 0, WHITE_MANA, "base")
    add(engine, 0, "white_05_03_01_00", "hand")  # Destroy enemies costing at most three.
    queen = add(engine, 1, "yellow_07_01_EX03_00", rested=True)
    assert not any(a.kind == "play_card" for a in choices(engine, policy))
    assert queen.rested
    add(engine, 1, "green_01_01_03_00")
    assert any(a.kind == "play_card" for a in choices(engine, policy))


def test_spell_with_future_targets_survives_empty_field():
    engine, policy = table()
    for _ in range(2):
        add(engine, 0, "blue_00_01_00_00", "base")
    source = add(engine, 0, "blue_02_03_01_00", "hand")
    policy.bind_deck(0, {source.card.id: 1}, ())
    legal = engine.legal_flash_actions(source.owner)
    with policy.view(engine, "choose_flash"):
        assert len(legal) == 2 and candidates(policy.policy, engine, legal, flash=True) == legal
