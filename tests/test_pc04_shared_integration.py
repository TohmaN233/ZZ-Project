import copy
import random
from pathlib import Path

import pytest

import zz.decks
from zz.cards import CARD_REGISTRY
from zz.effects import EffectSpec, EffectTiming, effect_target_filter
from zz.engine import Engine, IllegalActionError
from zz.enums import AreaType, CardType, Color, Side, Step
from zz.forces import F_CHIRON
from zz.model import Card, CardInstance, Context, ForceInstance, GameState, Player
from zz.multiplayer.views import build_player_view
from zz.web.debug_tools import add_debug_card_to_zone, setup_debug_fixed_board, setup_debug_lab
from zz.web.session import GameSession
from tools.run_semantic_scenario import ScenarioRunner


def game():
    player, opponent = Player("P1", Side.P1), Player("P2", Side.P2)
    engine = Engine(GameState([player, opponent], step=Step.MAIN), random.Random(3))
    return engine, player, opponent


def put(engine, player, card, area):
    if isinstance(card, str):
        card = CARD_REGISTRY[card]
    instance = CardInstance(card, player, iid=engine.state.allocate_iid(), area=area)
    getattr(player, area.value).append(instance)
    return instance


@pytest.mark.parametrize("bs_card", ["purple_01_01_04_00", "purple_01_01_04_01"])
def test_shikitsuru_counts_rested_bs_field_minion_as_mana_on_summon_and_switch(bs_card):
    engine, player, _ = game()
    mana = put(engine, player, bs_card, AreaType.FIELD)
    player.movement_right_count = 1
    engine.move_card(mana, "field_to_base")
    assert mana in player.base and mana.rested
    put(engine, player, "purple_00_00_03_03", AreaType.BASE)
    put(engine, player, "colorless_00_00_04_03", AreaType.BASE)
    for _ in range(3):
        put(engine, player, "purple_01_01_04_01", AreaType.DECK)
    engine.play_card(put(engine, player, "purple_02_01_04_01", AreaType.HAND))
    assert len(player.hand) == 1
    demon = put(engine, player, "purple_02_01_04_00", AreaType.HAND)
    engine.summon_from_hand(player, demon)
    engine.triggers.resolve_all()
    assert len(player.hand) == 2


@pytest.mark.parametrize("mana,draws", [("purple_00_00_04_02", 1), ("purple_00_00_03_03", 0)])
def test_shikitsuru_checks_only_friendly_base_races_after_payment(mana, draws):
    engine, player, opponent = game()
    put(engine, player, mana, AreaType.BASE)
    put(engine, player, "colorless_00_00_04_03", AreaType.BASE)
    put(engine, player, "purple_01_01_04_01", AreaType.FIELD)
    put(engine, opponent, "purple_01_01_04_00", AreaType.BASE)
    put(engine, player, "purple_01_01_04_01", AreaType.DECK)
    engine.play_card(put(engine, player, "purple_02_01_04_01", AreaType.HAND))
    assert len(player.hand) == draws


def test_pc04_reduction_counts_own_field_instances_and_preserves_colored_cost():
    engine, player, opponent = game()
    hand = put(engine, player, "red_09_01_04_02", AreaType.HAND)
    put(engine, player, "red_01_00_04_00", AreaType.FIELD).rested = True
    put(engine, player, "colorless_02_01_04_01", AreaType.FIELD)
    token = Card("test_red_token", "赤トークン", "Red token", CardType.F_MINION,
                 is_token=True, printed_color=Color.RED)
    put(engine, player, token, AreaType.FIELD).rested = True
    put(engine, player, "red_01_00_04_00", AreaType.BASE)
    put(engine, opponent, "red_01_00_04_00", AreaType.FIELD)
    assert engine.effective_cost(player, hand) == {Color.RED: 3, Color.COLORLESS: 2}
    put(engine, player, token, AreaType.FIELD)
    put(engine, player, token, AreaType.FIELD)
    cost = engine.effective_cost(player, hand)
    assert cost.get(Color.RED) == 3 and cost.get(Color.COLORLESS, 0) == 0
    engine.state.active_idx = 1
    assert engine.effective_cost(player, hand) == {Color.RED: 3, Color.COLORLESS: 2}


def test_mixed_color_reduction_counts_each_minion_once():
    engine, player, _ = game()
    hand = put(engine, player, "colorless_12_02_04_00", AreaType.HAND)
    put(engine, player, "red_01_00_04_00", AreaType.FIELD)
    put(engine, player, "colorless_04_02_04_01", AreaType.FIELD)
    token = Card("test_yellow_token", "黄トークン", "Yellow token", CardType.F_MINION,
                 is_token=True, printed_color=Color.YELLOW)
    put(engine, player, token, AreaType.FIELD)
    put(engine, player, token, AreaType.FIELD)
    assert engine.effective_cost(player, hand) == {Color.COLORLESS: 7}


def test_official_yellow_token_fixture_is_not_deck_buildable():
    from zz.decks import is_catalog_card_id, is_user_deck_card_id

    session = GameSession(seed=906, mode="god")
    token_id = "yellow_02_03_EX04c_00"
    result = add_debug_card_to_zone(session, token_id, side="P1", zone="field")
    token = next(ci for ci in session.engine.state.players[0].field if ci.iid == result["added"]["iid"])
    assert token.card.is_token and token.card.type is CardType.F_MINION
    assert token.card.printed_color is Color.YELLOW
    assert not is_catalog_card_id(token_id) and not is_user_deck_card_id(token_id)
    with pytest.raises(ValueError):
        add_debug_card_to_zone(session, token_id, side="P1", zone="hand")


def test_neutral_mana_pays_colored_field_minion_cost_only_on_owners_turn():
    engine, player, _ = game()
    put(engine, player, "colorless_05_01_04_01", AreaType.FIELD)
    mana = put(engine, player, "colorless_00_00_04_00", AreaType.BASE)
    minion = put(engine, player, "blue_01_02_01_00", AreaType.HAND)
    magic = put(engine, player, "blue_01_02_04_00", AreaType.HAND)
    assert engine._can_pay(player, engine.effective_cost(player, minion), minion)
    assert not engine._can_pay(player, engine.effective_cost(player, magic), magic)
    engine._pay(player, engine.effective_cost(player, minion), ci_being_paid_for=minion)
    assert mana.rested
    mana.rested = False
    engine.state.active_idx = 1
    assert not engine._can_pay(player, engine.effective_cost(player, minion), minion)


def test_pc04_placement_evolution_tracks_all_owner_zones_without_family_limit():
    engine, player, opponent = game()
    regions = (AreaType.BASE, AreaType.FIELD, AreaType.HAND, AreaType.DECK,
               AreaType.TRASH, AreaType.REMOVED, AreaType.RESOLVING)
    copies = [put(engine, player, "colorless_00_00_04_00", area) for area in regions]
    enemy = put(engine, opponent, "colorless_00_00_04_00", AreaType.HAND)
    copies[1].bp_mod = 200
    copies[1].rested = True
    blessing = CardInstance(CARD_REGISTRY["colorless_00_00_04_03"], player,
                            iid=engine.state.allocate_iid(), area=AreaType.BLESSING)
    copies[1].blessings.append(blessing)
    ctx = Context(controller=player, source=copies[0])
    assert engine.apply_pc03_evolution(source=copies[0], context=ctx,
                                       upgrades=[("colorless_00_00_04_00", "colorless_00_00_04_01")])
    assert all(ci.card.id == "colorless_00_00_04_01" for ci in copies)
    assert engine.apply_pc03_evolution(source=copies[0], context=ctx,
                                       upgrades=[("colorless_00_00_04_01", "colorless_00_00_04_02")])
    assert all(ci.card.id == "colorless_00_00_04_02" for ci in copies)
    assert enemy.card.id == "colorless_00_00_04_00"
    assert copies[1].bp_mod == 200 and copies[1].rested and copies[1].blessings == [blessing]
    assert engine.add_card_from_outside_to_hand(player, "colorless_00_00_04_00").card.id == "colorless_00_00_04_02"
    assert not player.pc03_evolution_turns


def test_non_core_blessing_restriction_keeps_core_legal():
    engine, player, opponent = game()
    host = put(engine, player, "red_09_01_04_02", AreaType.FIELD)
    core = put(engine, player, "colorless_00_00_04_03", AreaType.BASE)
    brave = put(engine, player, "red_00_00_04_06", AreaType.BASE)
    ward = put(engine, opponent, "purple_07_01_04_00", AreaType.FIELD)
    player.movement_right_count = 1
    assert engine.can_bless(core, host)
    assert not engine.can_bless(brave, host)
    opponent.field.remove(ward)
    assert engine.can_bless(brave, host)


def test_blessed_host_is_protected_from_opponent_rest_and_destruction():
    engine, player, opponent = game()
    host = put(engine, player, "red_09_01_04_02", AreaType.FIELD)
    mana = put(engine, player, "white_00_00_04_07", AreaType.BASE)
    enemy = put(engine, opponent, "red_01_00_04_00", AreaType.FIELD)
    own = put(engine, player, "red_01_00_04_00", AreaType.FIELD)
    player.movement_right_count = 1
    engine.bless(mana, host)

    def rest(source, state, ctx):
        state.engine.rest_target(ctx.target)

    effect = EffectSpec(EffectTiming.ON_CAST_MAGIC, rest, target_kind="enemy_minion")
    engine._run_effect_callback(rest, enemy, engine.state,
                                Context(controller=opponent, source=enemy, target=host), effect=effect)
    assert not host.rested
    engine.destroy_target(host, enemy)
    assert host in player.field
    engine.destroy_target(host, own)
    assert host in player.trash


@pytest.mark.parametrize("arcana_id", ["blue_01_02_04_01", "blue_03_02_04_01"])
def test_next_blue_arcana_is_free_only_after_successful_cast(arcana_id):
    from zz.ai import PassOnlyPolicy

    engine, player, _ = game()
    engine.set_policies(PassOnlyPolicy(), PassOnlyPolicy())
    arcana = put(engine, player, arcana_id, AreaType.HAND)
    other = put(engine, player, "blue_01_02_04_00", AreaType.HAND)
    flag = "turn:pc04_next_blue_arcana_magic_zero_cost"
    player.flags.add(flag)
    assert engine.effective_cost(player, arcana) == {}
    assert engine.effective_cost(player, other).get(Color.BLUE) == 1
    with pytest.raises(IllegalActionError):
        engine.play_card(other)
    assert flag in player.flags
    engine.play_card(arcana)
    assert flag not in player.flags
    assert arcana in player.removed and arcana not in player.trash
    assert "turn:pc04_arcana_card_used" in player.flags


def test_trash_return_replacement_enters_field_before_hand_capacity():
    engine, player, _ = game()
    card = put(engine, player, "purple_03_01_04_02", AreaType.TRASH)
    for _ in range(10):
        put(engine, player, "red_01_00_04_00", AreaType.HAND)
    engine.ignore_hand_cap = False
    assert engine.add_to_hand(player, card, from_area=AreaType.TRASH)
    assert card in player.field and card not in player.hand and card not in player.trash


def test_deck_placement_and_real_copy_do_not_replay_summon_effects():
    engine, player, opponent = game()
    card = put(engine, player, "red_07_01_04_00", AreaType.DECK)
    enemy = put(engine, opponent, "red_01_00_04_00", AreaType.FIELD)
    source = put(engine, player, "yellow_04_01_04_00", AreaType.FIELD)
    engine.put_field_minion_from_deck(player, card, source=source)
    assert card in player.field and enemy in opponent.field
    copy = engine.create_minion_copy(player, card, source=source)
    assert copy in player.field and copy is not card and copy.card.id == card.card.id
    assert not copy.card.is_token and enemy in opponent.field


def test_refresh_all_respects_existing_activation_lock():
    engine, player, _ = game()
    source = put(engine, player, "colorless_10_02_04_00", AreaType.HAND)
    locked = put(engine, player, "red_01_00_04_00", AreaType.FIELD)
    free = put(engine, player, "red_01_00_04_00", AreaType.FIELD)
    mana = put(engine, player, "red_00_00_04_00", AreaType.BASE)
    locked.rested = free.rested = mana.rested = True
    engine.prevent_activation_until_next_standby_end(locked)
    engine.activate_all_minions_and_mana(player, source=source)
    assert locked.rested and not free.rested and not mana.rested


def test_outside_core_at_full_base_requires_owner_replacement():
    session = GameSession(seed=902, mode="god")
    setup_debug_lab(session, "colorless_04_02_04_01", zone="hand", compact_board=True)
    player = session.engine.state.players[0]
    while len(player.base) < 10:
        add_debug_card_to_zone(session, "mana_token", side="P1", zone="base")
    setup_debug_fixed_board(session, active_side="P1", control_both=True, preserve_board=True, step="main")
    source = next(ci for ci in player.hand if ci.card.id == "colorless_04_02_04_01")
    play_id = next(key for key, action in session._options.items()
                   if getattr(action, "kind", None) == "play_card" and action.payload.get("iid") == source.iid)
    assert session.choose(session.prompt["id"], play_id)["error"] is None
    assert session.prompt["kind"] == "effect_target" and session.prompt["playerSide"] == "P1"
    assert session.prompt["choiceKind"] == "ally_base"
    option = session.prompt["options"][-1]
    assert session.choose(session.prompt["id"], option["id"])["error"] is None
    assert len(player.base) == 10
    assert any(ci.card.id == "colorless_00_00_04_03" and ci.rested for ci in player.base)


@pytest.mark.parametrize("card_id,expected_sides", [
    ("purple_03_02_04_02", ("P2", "P1")),
    ("purple_09_01_04_01", ("P1", "P2")),
])
def test_effect_chooser_and_followup_chooser_use_correct_player(card_id, expected_sides):
    root = Path(__file__).resolve().parents[1]
    runner = ScenarioRunner(root / f"tests/semantic_scenarios/pc04/{card_id}-positive.json", root)
    for call in runner.spec["setup"]:
        response = runner._apply_setup(call)
        runner._apply_captures(response, call)
    actions = runner.spec["actions"]
    runner._run_action(actions[0])
    assert runner.session.prompt["playerSide"] == expected_sides[0]
    runner._run_action(actions[1])
    assert runner.session.prompt["playerSide"] == expected_sides[1]
    runner._run_action(actions[2])


@pytest.mark.parametrize("has_target", [True, False])
def test_bal_gunner_announces_draw_and_destruction_once(has_target):
    root = Path(__file__).resolve().parents[1]
    runner = ScenarioRunner(root / "tests/semantic_scenarios/pc04/red_00_00_04_06-positive.json", root)
    for call in runner.spec["setup"]:
        if not has_target and "weak" in call.get("capture", {}):
            continue
        response = runner._apply_setup(call)
        runner._apply_captures(response, call)
    bless, attack, choose_force, destroy = runner.spec["actions"]
    for action in (bless, attack, choose_force):
        runner._run_action(action)

    events = [event for event in runner.state["animationEvents"]
              if event["type"] in {"attack", "effect", "draw", "destroy"}]
    assert [event["type"] for event in events] == ["attack", "effect", "draw"]
    assert "自分はカードを1枚引き、相手のBP300以下のミニオン1体を破壊する。" in events[1]["effectTextJp"]
    assert events[2]["count"] == 1
    if not has_target:
        assert runner.state["prompt"]["kind"] != "effect_target"
        return
    assert {option["cardIid"] for option in runner.state["prompt"]["options"]} == {runner.captures["weak"]}
    runner._run_action(destroy)
    assert [event["type"] for event in runner.state["animationEvents"]
            if event["type"] in {"effect", "draw", "destroy"}] == ["destroy"]
    runner._run_assertions()


@pytest.mark.parametrize("placement", ["brave", "other"])
def test_leogulus_chains_after_placing_brave_this_turn(placement):
    from tests.test_public_base_rules import choose_kind, lab

    session, owner = lab("red_04_01_04_00", base_count=4)
    engine = session.engine
    source = next(card for card in owner.hand if card.card.id == "red_04_01_04_00")
    put(engine, owner, "red_00_00_03_00", AreaType.BASE)
    put(engine, owner, "red_00_00_03_00", AreaType.BASE)
    put(engine, owner, "red_00_00_04_06", AreaType.BASE)
    mana_id = "red_00_00_04_06" if placement == "brave" else "red_00_00_03_00"
    mana = put(engine, owner, mana_id, AreaType.HAND)
    drawn = put(engine, owner, "blue_00_01_00_00", AreaType.DECK)
    victim = put(engine, engine.state.opponent, "red_00_01_04_00", AreaType.FIELD)
    owner.flags.clear()
    engine.state.step = Step.MANA
    session._prompt_main_action()
    assert choose_kind(session, "play_to_base", iid=mana.iid)["error"] is None
    assert choose_kind(session, "play_card", iid=source.iid)["error"] is None
    option = next(option for option in session.prompt["options"] if option.get("cardIid") == victim.iid)
    assert session.choose(session.prompt["id"], option["id"])["error"] is None
    assert victim in engine.state.opponent.trash
    assert (drawn in owner.hand) is (placement == "brave")


@pytest.mark.parametrize("other_target", [True, False])
def test_rising_apollo_cannot_target_the_defeated_blocker(other_target):
    root = Path(__file__).resolve().parents[1]
    runner = ScenarioRunner(root / "tests/semantic_scenarios/pc04/red_09_01_04_00-positive.json", root)
    for call in runner.spec["setup"]:
        if not other_target and "victim" in call.get("capture", {}):
            continue
        response = runner._apply_setup(call)
        runner._apply_captures(response, call)
    for action in runner.spec["actions"][:-1]:
        runner._run_action(action)
    assert runner.captures["blocker"] in {card["iid"] for card in runner.state["players"]["opponent"]["trash"]}
    if other_target:
        assert runner.state["prompt"]["kind"] == "effect_target"
        assert {option["cardIid"] for option in runner.state["prompt"]["options"]} == {runner.captures["victim"]}
        runner._run_action(runner.spec["actions"][-1])
        runner._run_assertions()
    else:
        assert runner.state["prompt"]["kind"] != "effect_target"


def test_team_armor_keeps_state_requests_working_after_another_minion_enters():
    from tests.test_public_base_rules import choose_kind

    root = Path(__file__).resolve().parents[1]
    runner = ScenarioRunner(root / "tests/semantic_scenarios/pc04/white_04_02_04_00-positive.json", root)
    for call in runner.spec["setup"]:
        runner._apply_setup(call)
    session = runner.session
    engine = session.engine
    owner, opponent = engine.state.players
    protected = next(ci for ci in owner.field if ci.card.id == "white_02_01_04_02")
    late_minion = put(engine, owner, "red_00_01_04_00", AreaType.HAND)
    protected_template = protected.card
    original_hooks = (protected_template.effect_targetable, protected_template.effect_protection)
    session._prompt_main_action()

    runner._run_action(runner.spec["actions"][0])
    assert choose_kind(session, "play_card", iid=late_minion.iid)["error"] is None
    field = {card["iid"]: card for card in session.state_dto()["players"]["human"]["field"]}
    assert late_minion.iid in field and protected.iid in field
    assert any(effect["kind"] == "turn_effect_selection_immunity"
               for effect in field[protected.iid]["activeEffects"])
    assert not any(effect["kind"] == "turn_effect_selection_immunity"
                   for effect in field[late_minion.iid]["activeEffects"])

    bomb = next(ci for ci in opponent.hand if ci.card.id == "red_01_02_03_00")
    assert not engine._can_effect_select(bomb, protected)
    assert engine._can_effect_select(bomb, late_minion)
    assert not engine.is_protected_from_card_effect(protected, source=bomb, operation="battle")
    engine.destroy_target(protected, source=bomb)
    engine.destroy_target(late_minion, source=bomb)
    assert protected in owner.field and late_minion in owner.trash
    assert (protected_template.effect_targetable, protected_template.effect_protection) == original_hooks
    put(engine, opponent, "red_00_00_04_00", AreaType.DECK)
    assert choose_kind(session, "end_turn")["error"] is None
    assert engine._can_effect_select(bomb, protected)


def test_double_brave_announces_once_and_destroys_both_minions():
    engine, player, opponent = game()
    class FirstTarget:
        def choose_target(self, _engine, _kind, _minimum, maximum, eligible):
            return eligible[:maximum]

    policy = FirstTarget()
    engine.set_policies(policy, policy)
    host = put(engine, player, "red_09_01_04_02", AreaType.FIELD)
    host.summoning_sickness = False
    player.movement_right_count = 2
    for _ in range(2):
        brave = put(engine, player, "red_00_00_04_07", AreaType.BASE)
        engine.bless(brave, host)
        put(engine, opponent, Card("enemy", "enemy", "enemy", CardType.F_MINION, bp=700), AreaType.FIELD)

    engine.declare_attack(host, engine.legal_attack_targets(host)[0])

    assert len([source for source, _, _ in engine.effect_events if source is host]) == 1
    assert len(opponent.trash) == 2


def test_opponent_ai_chooses_its_target_without_user_prompt():
    root = Path(__file__).resolve().parents[1]
    runner = ScenarioRunner(root / "tests/semantic_scenarios/pc04/purple_03_02_04_02-positive.json", root)
    for original in runner.spec["setup"]:
        call = dict(original)
        if call.get("path") == "/api/debug/fixed-board":
            call["payload"] = {**call["payload"], "controlBoth": False}
        response = runner._apply_setup(call)
        runner._apply_captures(response, call)
    runner._run_action(runner.spec["actions"][0])
    assert runner.session.prompt["playerSide"] == "P1"
    assert runner.captures["enemy"] in [ci.iid for ci in runner.session.engine.state.players[1].trash]


def test_opponent_ai_chooses_followup_discards_without_user_prompt():
    root = Path(__file__).resolve().parents[1]
    runner = ScenarioRunner(root / "tests/semantic_scenarios/pc04/purple_09_01_04_01-positive.json", root)
    for original in runner.spec["setup"]:
        call = dict(original)
        if call.get("path") == "/api/debug/fixed-board":
            call["payload"] = {**call["payload"], "controlBoth": False}
        response = runner._apply_setup(call)
        runner._apply_captures(response, call)
    runner._run_action(runner.spec["actions"][0])
    runner._run_action(runner.spec["actions"][1])
    opponent = runner.session.engine.state.players[1]
    assert {runner.captures["opp1"], runner.captures["opp2"]}.issubset({ci.iid for ci in opponent.trash})
    assert runner.session.prompt["kind"] == "main_action"


def test_dynamic_top_six_is_private_and_reveals_only_selected_colored_card():
    session = GameSession(seed=903, mode="god")
    setup_debug_lab(session, "colorless_01_02_04_00", zone="hand", compact_board=True)
    player = session.engine.state.players[0]
    player.base.clear()
    player.deck.clear()
    for _ in range(6):
        put(session.engine, player, "red_00_00_04_00", AreaType.BASE)
    for _ in range(5):
        put(session.engine, player, "colorless_00_00_03_00", AreaType.DECK)
    selected = put(session.engine, player, "blue_03_01_04_02", AreaType.DECK)
    beyond = put(session.engine, player, "green_03_01_04_00", AreaType.DECK)
    setup_debug_fixed_board(session, active_side="P1", control_both=True, preserve_board=True, step="main")
    source = next(ci for ci in player.hand if ci.card.id == "colorless_01_02_04_00")
    play_id = next(key for key, action in session._options.items()
                   if getattr(action, "kind", None) == "play_card" and action.payload.get("iid") == source.iid)
    state = session.choose(session.prompt["id"], play_id)
    prompt = state["prompt"]
    assert prompt["choiceKind"] == "top6_card" and len(prompt["revealedCards"]) == 6
    assert [option["cardIid"] for option in prompt["options"] if option.get("cardIid")] == [selected.iid]
    opponent = build_player_view(session, player_id="player_2", revision=1, state_hash="private")
    assert opponent["prompt"] is None
    option = next(option for option in prompt["options"] if option.get("cardIid") == selected.iid)
    result = session.choose(prompt["id"], option["id"])
    assert [item["card"]["iid"] for item in result["publicReveals"]] == [selected.iid]
    assert selected in player.hand and player.deck[0] is beyond


def test_grouped_destruction_triggers_once_but_separate_effects_trigger_twice():
    engine, player, opponent = game()
    listener = put(engine, player, "purple_08_01_04_00", AreaType.FIELD)
    victims = [put(engine, opponent, "red_01_00_04_00", AreaType.FIELD) for _ in range(4)]
    for _ in range(3):
        put(engine, player, "blue_00_00_04_00", AreaType.DECK)

    def destroy_group(source, state, ctx):
        for victim in ctx.target:
            state.engine.destroy_target(victim, source)

    effect = EffectSpec(EffectTiming.ON_CAST_MAGIC, destroy_group)
    engine._run_effect_callback(destroy_group, listener, engine.state,
                                Context(controller=player, source=listener, target=victims[:2]), effect=effect)
    engine.triggers.resolve_all()
    assert len(player.hand) == 1
    for victim in victims[2:]:
        engine.destroy_target(victim, listener)
    assert len(player.hand) == 3


def test_grouped_bs_revival_pays_one_base_and_restores_both():
    engine, player, _ = game()
    source = put(engine, player, "purple_09_01_04_00", AreaType.FIELD)
    put(engine, player, "purple_09_01_04_00", AreaType.FIELD)
    victims = [put(engine, player, "red_01_00_04_00", AreaType.FIELD) for _ in range(2)]
    mana = put(engine, player, "red_00_00_04_00", AreaType.BASE)
    unspent = put(engine, player, "red_00_00_04_00", AreaType.BASE)

    class FirstTarget:
        def choose_target(self, _engine, _kind, _minimum, maximum, eligible):
            return eligible[:maximum]

    engine.set_policies(FirstTarget(), FirstTarget())

    def destroy_group(listener, state, ctx):
        for victim in ctx.target:
            state.engine.destroy_target(victim, listener)

    effect = EffectSpec(EffectTiming.ON_CAST_MAGIC, destroy_group)
    engine._run_effect_callback(destroy_group, source, engine.state,
                                Context(controller=player, source=source, target=victims), effect=effect)
    engine.triggers.resolve_all()
    assert mana in player.trash and player.base == [unspent]
    assert all(victim in player.field and victim.rested for victim in victims)


def test_grouped_own_destruction_prompts_opponent_for_one_discard():
    session = GameSession(seed=904, mode="god")
    setup_debug_lab(session, "purple_08_01_04_00", zone="field", compact_board=True)
    player, opponent = session.engine.state.players
    source = next(ci for ci in player.field if ci.card.id == "purple_08_01_04_00")
    core_iid = add_debug_card_to_zone(session, "colorless_00_00_04_03", side="P1", zone="base")["added"]["iid"]
    victims = [put(session.engine, player, "red_01_00_04_00", AreaType.FIELD) for _ in range(2)]
    opponent.hand.clear()
    cards = [put(session.engine, opponent, "blue_00_00_04_00", AreaType.HAND) for _ in range(2)]
    setup_debug_fixed_board(session, active_side="P1", control_both=True, preserve_board=True, step="main")
    player.movement_right_count = 1
    session._clear_prompt()
    session.engine.bless(next(ci for ci in player.base if ci.iid == core_iid), source)

    def destroy_group(listener, state, ctx):
        for victim in ctx.target:
            state.engine.destroy_target(victim, listener)

    effect = EffectSpec(EffectTiming.ON_CAST_MAGIC, destroy_group)
    session.engine._run_effect_callback(destroy_group, source, session.engine.state,
                                        Context(controller=player, source=source, target=victims), effect=effect)
    session.engine.triggers.resolve_all()
    assert session.prompt["kind"] == "effect_target" and session.prompt["playerSide"] == "P2"
    option = next(option for option in session.prompt["options"] if option.get("cardIid") == cards[1].iid)
    assert session.choose(session.prompt["id"], option["id"])["error"] is None
    assert cards[1] in opponent.trash and cards[0] in opponent.hand


def test_grouped_revival_at_full_field_prompts_for_two_replacements():
    session = GameSession(seed=905, mode="god")
    setup_debug_lab(session, "purple_09_01_04_00", zone="field", compact_board=True)
    player = session.engine.state.players[0]
    source = next(ci for ci in player.field if ci.card.id == "purple_09_01_04_00")
    victims = [put(session.engine, player, "red_01_00_04_00", AreaType.FIELD) for _ in range(2)]
    setup_debug_fixed_board(session, active_side="P1", control_both=True, preserve_board=True, step="main")
    session._clear_prompt()

    def destroy_group(listener, state, ctx):
        for victim in ctx.target:
            state.engine.destroy_target(victim, listener)

    effect = EffectSpec(EffectTiming.ON_CAST_MAGIC, destroy_group)
    session.engine._run_effect_callback(destroy_group, source, session.engine.state,
                                        Context(controller=player, source=source, target=victims), effect=effect)
    while len(player.field) < 5:
        put(session.engine, player, "green_03_01_04_00", AreaType.FIELD)
    session.engine.triggers.resolve_all()
    assert session.prompt["choiceKind"] == "ally_base"
    mana = session.prompt["options"][0]
    assert session.choose(session.prompt["id"], mana["id"])["error"] is None
    assert session.prompt["choiceKind"] == "ally_minion"
    assert session.prompt["requiredTargetCount"] == 2
    options = [option["id"] for option in session.prompt["options"] if option.get("cardId") == "green_03_01_04_00"][:2]
    assert len(options) == 2
    assert session.choose(session.prompt["id"], options[0], {"selectedOptionIds": options})["error"] is None
    assert len(player.field) == 5 and all(ci in player.field and ci.rested for ci in victims)


def test_magic_use_ward_applies_to_main_flash_and_direct_execution():
    engine, player, opponent = game()
    ward = put(engine, opponent, "white_09_01_04_00", AreaType.FIELD)
    core = CardInstance(CARD_REGISTRY["colorless_00_00_04_03"], opponent,
                        iid=engine.state.allocate_iid(), area=AreaType.BLESSING)
    ward.blessings.append(core)
    magic = put(engine, player, "purple_03_02_04_02", AreaType.HAND)
    assert not engine.can_use_card(player, magic)
    assert not any(a.kind == "play_card" and a.payload.get("iid") == magic.iid for a in engine.legal_actions())
    assert not any(a.kind == "play_card" and a.payload.get("iid") == magic.iid for a in engine.legal_flash_actions(player))
    with pytest.raises(IllegalActionError):
        engine.play_card(magic)
    ward.blessings.remove(core)
    assert engine.can_use_card(player, magic)


def test_dynamic_target_limits_follow_evoker_count_and_source_bp():
    engine, player, opponent = game()
    magic = put(engine, player, "colorless_04_02_04_00", AreaType.HAND)
    effect = magic.card.effects[0]
    target = put(engine, opponent, "green_03_01_04_00", AreaType.FIELD)
    matcher = effect_target_filter(engine, effect, source=magic)
    assert not matcher(target)
    put(engine, player, "red_00_00_04_00", AreaType.BASE)
    assert matcher(target)
    target.dp_mod = 1
    assert not matcher(target)

    attacker = put(engine, player, "yellow_02_01_04_02", AreaType.FIELD)
    attack_effect = attacker.card.effects[0]
    target.bp_mod = 0
    matcher = effect_target_filter(engine, attack_effect, source=attacker)
    target.bp_mod = engine.effective_bp(attacker)
    assert not matcher(target)
    target.bp_mod = -target.card.bp
    assert matcher(target)


@pytest.mark.parametrize("has_match", [True, False])
def test_orianna_scout_announces_before_opening_private_search(has_match):
    root = Path(__file__).resolve().parents[1]
    runner = ScenarioRunner(root / "tests/semantic_scenarios/pc04/yellow_01_02_04_00-positive.json", root)
    for call in runner.spec["setup"]:
        if not has_match and "yellow_minion" in call.get("capture", {}):
            continue
        response = runner._apply_setup(call)
        runner._apply_captures(response, call)
    play, select = runner.spec["actions"]
    runner._run_action(play)
    assert runner.state["prompt"]["choiceKind"] == "top3_card"
    effects = [event for event in runner.state["animationEvents"] if event["type"] == "effect"]
    assert len(effects) == 1
    assert "自分のデッキを上から3枚見て" in effects[0]["effectTextJp"]

    owner = runner.session.engine.state.active
    if has_match:
        runner._run_action(select)
        result = runner.state
        assert runner.captures["yellow_minion"] in {card.iid for card in owner.hand}
        assert runner.captures["yellow_minion"] not in {card.iid for card in owner.deck}
        assert [row["card"]["iid"] for row in result["publicReveals"]] == [runner.captures["yellow_minion"]]
    else:
        prompt = runner.session.prompt
        assert all(option["kind"] == "effect_target_skip" for option in prompt["options"])
        result = runner.session.choose(prompt["id"], prompt["options"][0]["id"])
        assert not result["publicReveals"]
    assert not any(event["type"] == "effect" for event in result["animationEvents"])
    assert any(card.card.id == "yellow_01_02_04_00" for card in owner.removed)
    assert any(card.card.id == "yellow_02_02_04_01" for card in owner.hand)


@pytest.mark.parametrize("timing", ["summon", "bless"])
def test_patrol_drone_can_discard_the_card_it_just_drew(timing):
    from tests.test_public_base_rules import choose_kind, lab

    session, owner = lab("white_03_01_04_00", zone="hand" if timing == "summon" else "field", base_count=5)
    engine = session.engine
    drawn = put(engine, owner, "white_03_01_04_02", AreaType.DECK)
    source = next(card for card in (*owner.hand, *owner.field) if card.card.id == "white_03_01_04_00")
    if timing == "summon":
        session._prompt_main_action()
        dto = choose_kind(session, "play_card", iid=source.iid)
    else:
        mana = put(engine, owner, "colorless_00_00_04_03", AreaType.BASE)
        session._prompt_main_action()
        dto = choose_kind(session, "bless", mana_iid=mana.iid, target_iid=source.iid)

    assert drawn in owner.hand
    assert [event["type"] for event in dto["animationEvents"] if event["type"] in {"effect", "draw"}] == ["effect", "draw"]
    option = next(item for item in session.prompt["options"] if item.get("cardIid") == drawn.iid)
    dto = session.choose(session.prompt["id"], option["id"])
    assert dto["error"] is None and drawn in owner.trash
    assert not any(event["type"] in {"effect", "draw"} for event in dto["animationEvents"])


@pytest.mark.parametrize("has_valid_target", [True, False])
def test_lloyd_vanish_only_offers_minions_within_highest_force_life(has_valid_target):
    from tests.test_public_base_rules import choose_kind, lab

    session, owner = lab("white_04_02_04_01", base_count=5)
    engine = session.engine
    opponent = engine.state.opponent
    owner.forces = [ForceInstance(F_CHIRON, owner, life=2), ForceInstance(F_CHIRON, owner, life=1)]
    source = next(card for card in owner.hand if card.card.id == "white_04_02_04_01")
    valid = put(engine, opponent, "white_02_01_04_02", AreaType.FIELD) if has_valid_target else None
    invalid = put(engine, opponent, "white_03_01_04_00", AreaType.FIELD)
    session._prompt_main_action()
    assert choose_kind(session, "play_card", iid=source.iid)["error"] is None
    if valid is not None:
        assert {item.get("cardIid") for item in session.prompt["options"]} == {valid.iid}
        option = session.prompt["options"][0]
        assert session.choose(session.prompt["id"], option["id"])["error"] is None
        assert valid in opponent.trash
    else:
        assert session.prompt["kind"] == "main_action"
    assert invalid in opponent.field and source in owner.removed


def test_northernbeard_finishes_block_effect_before_battle():
    root = Path(__file__).resolve().parents[1]
    runner = ScenarioRunner(root / "tests/semantic_scenarios/pc04/white_00_01_04_00-positive.json", root)
    for call in runner.spec["setup"]:
        response = runner._apply_setup(call)
        runner._apply_captures(response, call)
    for action in runner.spec["actions"][:-1]:
        runner._run_action(action)
    assert runner.state["prompt"]["kind"] == "effect_target"
    assert [event["type"] for event in runner.state["animationEvents"]] == ["effect"]
    assert runner.session._attack.blocker.iid == runner.captures["primary"]
    assert runner.session._attack.blocker.area is AreaType.FIELD

    runner._run_action(runner.spec["actions"][-1])
    assert [event["type"] for event in runner.state["animationEvents"]][:3] == ["evolution", "block", "destroy"]
    runner._run_assertions()


def test_violent_stream_excludes_locked_gadphant_and_does_not_trigger_retreat():
    from tests.test_pc03_live_regressions import setup_game

    session, engine, owner, opponent = setup_game()
    magic = put(engine, owner, "blue_02_03_01_01", AreaType.HAND)
    gadphant = put(engine, opponent, "white_02_01_04_02", AreaType.FIELD)
    retreating = put(engine, opponent, "white_02_01_04_01", AreaType.FIELD)
    granim = put(engine, opponent, "white_04_01_04_00", AreaType.FIELD)
    assert engine._movement_locked(gadphant)
    assert not engine.move_target_to_base_asking_owner(gadphant, source=magic)
    engine._resolve_source_effects(magic, EffectTiming.ON_CAST_MAGIC, Context(controller=owner, source=magic))
    assert gadphant.iid not in {option.get("cardIid") for option in session.prompt["options"]}
    option = next(item for item in session.prompt["options"] if item.get("cardIid") == retreating.iid)
    result = session.choose(session.prompt["id"], option["id"])
    assert result["error"] is None and retreating in opponent.base and gadphant in opponent.field
    assert not any(event["type"] == "effect" and event["card"]["iid"] == retreating.iid
                   for event in result["animationEvents"])
    assert granim.bp_mod == 0


def test_forced_move_to_base_preserves_a_constant_movement_rule():
    engine, owner, opponent = game()
    source = put(engine, owner, "blue_02_03_01_01", AreaType.HAND)
    target = put(engine, opponent, "red_01_01_04_00", AreaType.FIELD)
    assert engine.move_target_to_base_asking_owner(target, rested=False, source=source)
    assert target in opponent.base and target.rested


def test_northernbeard_movement_lock_only_applies_on_its_own_turn():
    engine, owner, opponent = game()
    bear = put(engine, owner, "white_00_01_04_00", AreaType.FIELD)
    assert not engine.can_move_field_minion_to_base(bear)
    engine.state.active_idx = 1
    source = put(engine, opponent, "blue_02_03_01_01", AreaType.HAND)
    assert engine.move_target_to_base_asking_owner(bear, source=source)
    assert bear in owner.base


@pytest.mark.parametrize("mana_id,chain", [
    ("white_00_00_04_07", True),
    ("white_00_00_04_06", True),
    ("purple_00_00_04_07", True),
    ("red_00_00_04_06", True),
    ("red_00_00_03_00", False),
])
def test_granim_announces_chain_separately_from_resurge_grant(mana_id, chain):
    from tests.test_public_base_rules import choose_kind, lab

    session, owner = lab("white_04_01_04_00", base_count=5)
    engine = session.engine
    source = next(card for card in owner.hand if card.card.id == "white_04_01_04_00")
    mana = put(engine, owner, mana_id, AreaType.HAND)
    drawn = put(engine, owner, "blue_00_01_00_00", AreaType.DECK)
    engine.state.step = Step.MANA
    session._prompt_main_action()
    assert choose_kind(session, "play_to_base", iid=mana.iid)["error"] is None
    dto = choose_kind(session, "play_card", iid=source.iid)
    events = [event for event in dto["animationEvents"] if event["type"] in {"effect", "draw"}]
    assert [event["type"] for event in events] == (["effect", "draw", "effect"] if chain else ["effect"])
    if chain:
        assert "連携：「ブレイヴ」" in events[0]["effectTextJp"]
        assert "抽一张牌" in events[0]["effectTextZh"]
    assert "［再起］を付与" in events[-1]["effectTextJp"]
    assert (drawn in owner.hand) is chain


def test_igua_buggy_retreat_announces_only_the_rested_movement():
    from tests.test_public_base_rules import choose_kind, lab

    session, owner = lab("white_01_01_04_01", zone="field", base_count=2)
    buggy = next(card for card in owner.field if card.card.id == "white_01_01_04_01")
    owner.movement_right_count = 1
    session._prompt_main_action()
    dto = choose_kind(session, "move_card", iid=buggy.iid, direction="field_to_base")
    assert buggy in owner.base and buggy.rested
    event, = [event for event in dto["animationEvents"] if event["type"] == "effect"]
    assert "疲劳" in event["effectTextZh"] and "对手回合" not in event["effectTextZh"]
    assert "Rest State" in event["effectTextEn"] and "Opponent" not in event["effectTextEn"]
    assert "レスト状態" in event["effectTextJp"] and "相手のターン" not in event["effectTextJp"]


def test_retreat_and_passive_clauses_keep_separate_hints():
    session = GameSession(seed=907, mode="god")
    owner = session.engine.state.players[0]
    mask = put(session.engine, owner, "colorless_01_01_EX04_00", AreaType.BASE)
    effects = {e.official_timing: session._effect_text_fields(mask, e) for e in mask.card.effects}
    passive, retreat = effects["常時"], effects["後退時"]
    assert "疲劳" in passive["effectTextZh"] and "抽" not in passive["effectTextZh"]
    assert "抽" in retreat["effectTextZh"] and "疲劳" not in retreat["effectTextZh"]
    assert "Rest State" in passive["effectTextEn"] and "draw" not in passive["effectTextEn"]
    assert "draw" in retreat["effectTextEn"] and "Rest State" not in retreat["effectTextEn"]

    # Both printed paragraphs on this card have the same passive heading.
    red = put(session.engine, owner, "red_01_01_04_00", AreaType.BASE)
    move = next(e for e in red.card.effects if e.timing is EffectTiming.MOVE_TO_BASE)
    fields = session._effect_text_fields(red, move)
    assert "疲劳" in fields["effectTextZh"] and "BP+100" not in fields["effectTextZh"]


def test_multiple_callbacks_can_share_the_same_printed_paragraph():
    session = GameSession(seed=908, mode="god")
    owner = session.engine.state.players[0]
    source = put(session.engine, owner, "red_06_02_02c_00", AreaType.FIELD)
    for effect in source.card.effects:
        fields = session._effect_text_fields(source, effect)
        assert "抽" in fields["effectTextZh"] and "破坏" not in fields["effectTextZh"]
        assert "draw one card" in fields["effectTextEn"]


def test_summoner_beast_does_not_repeat_summon_text_on_evolution():
    session = GameSession(seed=909, mode="god")
    owner = session.engine.state.players[0]
    beast = put(session.engine, owner, "purple_05_01_03_03", AreaType.FIELD)
    effects = {e.official_timing: session._effect_text_fields(beast, e) for e in beast.card.effects}
    assert not effects["進化"]
    assert "破坏" in effects["召喚時"]["effectTextZh"]
    assert "BP+100" not in effects["召喚時"]["effectTextZh"]
    assert "BP+100" in effects["常時"]["effectTextZh"]
    assert "进化" not in effects["常時"]["effectTextZh"]
    assert "Whenever" in effects["常時"]["effectTextEn"]
    assert "Evolve" not in effects["常時"]["effectTextEn"]


def test_pc04_printed_races_are_used_in_rules_and_catalog():
    from zz.pc04 import PC04_CARD_IDS
    from zz.web.assets import AssetIndex
    from zz.web.catalog import catalog_dto

    dto = catalog_dto(AssetIndex(None))
    catalog = {row["id"]: row for row in dto["cards"]}
    for card_id in (
        "purple_00_00_04_06", "purple_00_00_04_07", "red_00_00_04_06",
        "red_00_00_04_07", "white_00_00_04_06", "white_00_00_04_07",
    ):
        assert CARD_REGISTRY[card_id].race_jp == "ブレイヴ"
        assert catalog[card_id]["filterValues"]["race"] == ["ブレイヴ"]
    race_options = next(group["options"] for group in dto["filters"] if group["id"] == "race")
    assert any(option["value"] == "ブレイヴ" and option["labelEn"] == "Brave" for option in race_options)

    third_races = {
        "blue_05_01_04_01": "モンスター", "blue_08_01_04_01": "ゴレイム",
        "colorless_12_02_04_00": "ドラゴン", "green_07_01_04_01": "モンスター",
        "green_08_01_04_00": "ビースト", "purple_07_01_04_01": "デーモン",
        "purple_08_01_04_00": "スケルトン", "purple_09_01_04_00": "デーモン",
        "red_08_01_04_01": "ドラゴン", "red_09_01_04_02": "ドラゴン",
        "white_07_01_04_00": "ソルジャー", "white_08_01_04_00": "ハンター",
        "yellow_07_01_04_01": "エンジェル", "yellow_08_01_04_00": "アーティスト",
    }
    for card_id, race in third_races.items():
        expected = ["BS", "光導", race]
        assert CARD_REGISTRY[card_id].race_jp.split("|") == expected
        assert catalog[card_id]["raceJp"] == expected
    assert catalog["colorless_05_02_EX02_04"]["raceJp"] == ["ソード", "閃光"]
    assert catalog["colorless_06_02_EX02_01"]["raceJp"] == ["ソード", "黒の剣士"]

    pc04_cards = [CARD_REGISTRY[card_id] for card_id in PC04_CARD_IDS]
    spells_with_race = [card for card in pc04_cards if card.type is CardType.MAGIC and card.race_jp]
    spell_titles = tuple(f"の第{stage}魔法" for stage in (1, 2, 3))
    assert len(spells_with_race) == 39
    for card in spells_with_race:
        assert card.race_jp == "アルカナ" and any(title in card.name_jp for title in spell_titles)
        assert "このカードは種族" in catalog[card.id]["abilityJp"]


def test_puha_and_fire_axe_show_their_printed_keywords():
    from zz.enums import Keyword
    from zz.web.localization import card_japanese_ability, card_translation

    puha = CARD_REGISTRY["yellow_06_01_04_00"]
    axe = CARD_REGISTRY["white_07_01_04_03"]
    assert Keyword.FLYING in puha.keywords and "飛来" in card_japanese_ability(puha)
    assert "飞来" in card_translation(puha.id)["ability_zh"]
    assert Keyword.REAWAKEN in axe.keywords and "再起" in card_japanese_ability(axe)
    assert "再起" in card_translation(axe.id)["ability_zh"]


def test_force_target_protection_lasts_through_next_opponent_turn():
    engine, player, opponent = game()
    magic = put(engine, player, "white_03_02_04_05", AreaType.HAND)
    for _ in range(3):
        put(engine, player, "white_00_00_04_00", AreaType.BASE)
    own_source = put(engine, player, "red_01_00_04_00", AreaType.FIELD)
    enemy_source = put(engine, opponent, "red_01_00_04_00", AreaType.FIELD)
    force = ForceInstance(F_CHIRON, player, life=4)
    player.forces.append(force)
    engine.play_card(magic)
    assert not engine._can_effect_select(enemy_source, force)
    assert engine._can_effect_select(own_source, force)
    engine._fire_turn_end_hooks()
    assert not engine._can_effect_select(enemy_source, force)
    engine.state.active_idx = 1
    engine._fire_turn_end_hooks()
    assert engine._can_effect_select(enemy_source, force)


def test_destroy_return_grant_is_instance_scoped_and_only_triggers_on_destruction():
    engine, player, _ = game()
    source = put(engine, player, "yellow_02_02_04_01", AreaType.HAND)
    granted = put(engine, player, "red_01_00_04_00", AreaType.FIELD)
    other = put(engine, player, "red_01_00_04_00", AreaType.FIELD)
    engine.grant_destroy_return_to_hand(granted, source=source)
    engine.destroy_target(other, source)
    assert other in player.trash and other not in player.hand
    engine.destroy_target(granted, source)
    assert granted in player.hand and granted not in player.trash


def test_action_lock_expires_after_target_owners_turn():
    engine, player, opponent = game()
    target = put(engine, opponent, "red_01_00_04_00", AreaType.FIELD)
    engine.apply_temporary_action_restriction(target, blocked_actions=("attack", "block", "move"),
                                              expires_after_turn_owner=opponent, expires_after_owner_turns=1)
    assert all(engine._action_restricted(target, action) for action in ("attack", "block", "move"))
    engine._fire_turn_end_hooks()
    assert engine._action_restricted(target, "attack")
    engine.state.active_idx = 1
    engine._fire_turn_end_hooks()
    assert not any(engine._action_restricted(target, action) for action in ("attack", "block", "move"))


@pytest.mark.parametrize("make_clone", [Engine.clone_for_simulation, copy.deepcopy])
def test_simulated_turn_end_does_not_reschedule_or_expire_live_action_locks(make_clone):
    engine, player, _ = game()
    card = put(engine, player, "red_01_00_04_00", AreaType.FIELD)
    engine.apply_temporary_action_restriction(card, blocked_actions=("attack",),
                                              expires_after_turn_owner=player, expires_after_owner_turns=1)
    def mark_with_defaults(target=card):
        target.flags.add("simulated_turn_finished")
    engine.schedule_turn_end_effect(player, mark_with_defaults)
    for _ in range(2):
        sim = make_clone(engine)
        other_card = sim.state.players[0].field[0]
        sim._fire_turn_end_hooks()
        assert len(engine._delayed_turn_end_effects) == 2
        assert len(sim._delayed_turn_end_effects) == 1
        assert "simulated_turn_finished" in other_card.flags
        assert "simulated_turn_finished" not in card.flags
        assert sim._action_restricted(other_card, "attack")
        sim._fire_turn_end_hooks()
        assert not sim._action_restricted(other_card, "attack")
        assert engine._action_restricted(card, "attack")


@pytest.mark.parametrize("second", ["colorless_00_00_04_03", "red_00_00_04_06"])
def test_two_core_or_mixed_blessings_follow_movement_and_stat_rules(second):
    engine, player, _ = game()
    host = put(engine, player, "red_09_01_04_02", AreaType.FIELD)
    first = put(engine, player, "colorless_00_00_04_03", AreaType.BASE)
    other = put(engine, player, second, AreaType.BASE)
    player.movement_right_count = 2
    engine.bless(first, host)
    engine.bless(other, host)
    assert host.blessings == [first, other]
    assert player.movement_right_count == 0
    assert engine.effective_bp(host) == host.card.bp + 300 + other.card.boost_bp


@pytest.mark.parametrize("second", ["colorless_00_00_04_03", "red_00_00_04_06"])
def test_two_blessings_are_available_through_session_choices(second):
    session = GameSession(seed=901, mode="god")
    setup_debug_lab(session, "red_09_01_04_02", zone="field", compact_board=True)
    player = session.engine.state.players[0]
    host = next(ci for ci in player.field if ci.card.id == "red_09_01_04_02")
    first = add_debug_card_to_zone(session, "colorless_00_00_04_03", side="P1", zone="base")["added"]["iid"]
    other = add_debug_card_to_zone(session, second, side="P1", zone="base")["added"]["iid"]
    setup_debug_fixed_board(session, active_side="P1", control_both=True, preserve_board=True, step="main")
    player.movement_right_count = player.movement_right_total = 2
    session._prompt_main_action()
    for iid in (first, other):
        option_id = next(key for key, action in session._options.items()
                         if getattr(action, "kind", None) == "bless"
                         and action.payload.get("iid") == iid
                         and action.payload.get("target_iid") == host.iid)
        assert session.choose(session.prompt["id"], option_id)["error"] is None
    assert [ci.iid for ci in host.blessings] == [first, other]
    while len(player.base) < 10:
        add_debug_card_to_zone(session, "mana_token", side="P1", zone="base")
    player.movement_right_count = 1
    session._prompt_main_action()
    option_id = next(key for key, action in session._options.items()
                     if getattr(action, "kind", None) == "move_card"
                     and action.payload.get("iid") == host.iid
                     and action.payload.get("direction") == "field_to_base")
    assert session.choose(session.prompt["id"], option_id)["error"] is None
    while session.prompt["kind"] in {"blessing_base_replacement", "effect_target"}:
        assert session.prompt["playerSide"] == "P1"
        count = session.prompt.get("requiredTargetCount", 1)
        ids = [option["id"] for option in session.prompt["options"][:count]]
        assert session.choose(session.prompt["id"], ids[0], {"selectedOptionIds": ids})["error"] is None
    assert len(player.base) == 10
    assert host in player.base and not host.blessings
    assert all(any(ci.iid == iid and ci.rested for ci in player.base) for iid in (first, other))


def test_whip_tripping_only_offers_minions_costing_no_more_than_own_life():
    from tests.test_public_base_rules import choose_kind, lab

    session, owner = lab("green_04_02_04_00", base_count=6)
    engine, opponent = session.engine, session.engine.state.opponent
    owner.life = 2
    magic = next(card for card in owner.hand if card.card.id == "green_04_02_04_00")
    legal = put(engine, opponent, "white_02_01_04_02", AreaType.FIELD)
    illegal = put(engine, opponent, "white_03_01_04_00", AreaType.FIELD)
    session._prompt_main_action()
    assert choose_kind(session, "play_card", iid=magic.iid)["error"] is None
    assert {item.get("cardIid") for item in session.prompt["options"]} == {legal.iid}
    assert session.prompt["requiredTargetCount"] == 1
    option = session.prompt["options"][0]
    assert session.choose(session.prompt["id"], option["id"])["error"] is None
    assert legal.rested and not illegal.rested
    assert magic in owner.removed and any(card.card.id == "green_05_02_04_00" for card in owner.hand)


@pytest.mark.parametrize("has_field_minion", [True, False])
def test_skull_charge_must_discard_one_eligible_field_minion_if_available(has_field_minion):
    from tests.test_public_base_rules import choose_kind, lab

    session, owner = lab("purple_01_02_04_00", base_count=4)
    engine = session.engine
    charge = next(card for card in owner.hand if card.card.id == "purple_01_02_04_00")
    magic = put(engine, owner, "purple_03_02_04_01", AreaType.DECK)
    mana = put(engine, owner, "purple_00_00_04_00", AreaType.DECK)
    field = put(engine, owner, "white_03_01_04_00", AreaType.DECK) if has_field_minion else None
    session._prompt_main_action()
    result = choose_kind(session, "play_card", iid=charge.iid)
    assert result["error"] is None
    assert session.prompt["choiceKind"] == "top3_card"
    assert {option.get("cardIid") for option in session.prompt["options"]} == ({field.iid} if field else {None})
    option = session.prompt["options"][0]
    result = session.choose(session.prompt["id"], option["id"])
    assert result["error"] is None
    assert not any(event["type"] == "effect" for event in result["animationEvents"])
    if field is not None:
        assert field in owner.trash
    assert magic in owner.deck and mana in owner.deck and charge in owner.removed
    assert any(card.card.id == "purple_03_02_04_01" for card in owner.hand)


@pytest.mark.parametrize("magic_id,has_legal_target", [
    (card_id, has_target)
    for card_id in ("colorless_04_02_04_00", "purple_01_02_04_01", "purple_02_02_04_00", "yellow_04_02_04_00")
    for has_target in (True, False)
])
def test_mandatory_magic_only_skips_when_no_target_is_legal(magic_id, has_legal_target):
    from tests.test_public_base_rules import choose_kind, lab

    session, owner = lab(magic_id, base_count=6)
    engine = session.engine
    magic = next(card for card in owner.hand if card.card.id == magic_id)
    put(engine, owner, "blue_00_00_03_00", AreaType.BASE)
    target_owner = owner if magic_id == "purple_01_02_04_01" else engine.state.opponent
    target = put(engine, target_owner, "white_03_01_04_00", AreaType.FIELD) if has_legal_target else None
    session._prompt_main_action()
    assert choose_kind(session, "play_card", iid=magic.iid)["error"] is None
    if target is not None:
        assert session.prompt["kind"] == "effect_target"
        assert {option.get("cardIid") for option in session.prompt["options"]} == {target.iid}
        selection = session.prompt["options"][0]
        assert session.choose(session.prompt["id"], selection["id"])["error"] is None
    else:
        assert session.prompt["kind"] == "main_action"
    assert magic not in owner.hand


@pytest.mark.parametrize("target_kind", ["player", "force"])
def test_marisa_grants_dp_to_the_minion_that_dealt_damage(target_kind):
    from tests.test_pc03_live_regressions import setup_game

    session, engine, owner, opponent = setup_game()
    marisa = put(engine, owner, "blue_04_01_04_00", AreaType.FIELD)
    attacker = put(engine, owner, "blue_03_01_04_00", AreaType.FIELD)
    mana = put(engine, owner, "blue_00_00_03_00", AreaType.BASE)
    mana.rested = target_kind == "force"
    if target_kind == "player":
        engine._damage_player(opponent, 1, source=attacker, damage_kind="minion_dp")
        assert session.prompt is None
    else:
        force = ForceInstance(F_CHIRON, opponent, life=4)
        opponent.forces = [force]
        engine._damage_force(force, 1, source=attacker, damage_kind="minion_dp")
        assert session.prompt["choiceKind"] == "ally_base"
    assert attacker.permanent_dp_mod == 1 and marisa.permanent_dp_mod == 0
    if target_kind == "force":
        option = session.prompt["options"][0]
        assert option["cardIid"] == mana.iid
        assert session.choose(session.prompt["id"], option["id"])["error"] is None
        assert not mana.rested and attacker.permanent_dp_mod == 1


@pytest.mark.parametrize("base_count", [0, 9, 10])
def test_tambourine_moves_all_eligible_minions_with_owner_replacements(base_count):
    from tests.test_public_base_rules import choose_kind, lab

    session, owner = lab("blue_06_01_04_00", base_count=7)
    engine, opponent = session.engine, session.engine.state.opponent
    owner.base.clear()
    opponent.base.clear()
    for _ in range(3):
        put(engine, owner, "blue_00_00_03_00", AreaType.BASE)
        put(engine, owner, "blue_00_01_00_00", AreaType.BASE)
    for _ in range(base_count):
        put(engine, opponent, "blue_00_01_00_00", AreaType.BASE)
    eligible = [put(engine, opponent, card_id, AreaType.FIELD)
                for card_id in ("red_02_01_04_00", "white_03_01_04_00")]
    eligible[0].flags.add("turn:pc04_team_armor")
    locked = put(engine, opponent, "white_02_01_04_02", AreaType.FIELD)
    too_expensive = put(engine, opponent, "white_04_01_04_00", AreaType.FIELD)
    source = next(card for card in owner.hand if card.card.id == "blue_06_01_04_00")
    session._prompt_main_action()
    assert choose_kind(session, "play_card", iid=source.iid)["error"] is None
    if base_count:
        count = base_count + len(eligible) - 10
        assert session.prompt["choiceKind"] == "ally_base"
        assert session.prompt["playerSide"] == opponent.side.name
        assert session.prompt["requiredTargetCount"] == count
        assert all(card in opponent.field for card in eligible)
        chosen = [option["id"] for option in session.prompt["options"][:count]]
        assert session.choose(session.prompt["id"], chosen[0], {"selectedOptionIds": chosen})["error"] is None
    assert all(card in opponent.base and card.rested for card in eligible)
    assert locked in opponent.field and too_expensive in opponent.field


@pytest.mark.parametrize("has_chain", [True, False])
def test_virche_searches_only_for_virches_chain(has_chain):
    from tests.test_public_base_rules import choose_kind, lab

    session, owner = lab("blue_08_01_04_00", base_count=9)
    engine = session.engine
    source = next(card for card in owner.hand if card.card.id == "blue_08_01_04_00")
    unrelated = put(engine, owner, "blue_05_02_04_00", AreaType.DECK)
    chain = put(engine, owner, "blue_04_02_04_00", AreaType.DECK) if has_chain else None
    session._prompt_main_action()
    assert choose_kind(session, "play_card", iid=source.iid)["error"] is None
    if chain is not None:
        options = [option for option in session.prompt["options"] if option.get("cardIid") is not None]
        assert [option["cardIid"] for option in options] == [chain.iid]
        result = session.choose(session.prompt["id"], options[0]["id"])
        assert result["error"] is None and chain in owner.hand
        assert [event["card"]["iid"] for event in result["publicReveals"]] == [chain.iid]
        assert engine.effective_cost(owner, chain) == {}
    else:
        assert session.prompt["kind"] == "main_action"
    assert unrelated in owner.deck


@pytest.mark.parametrize("destruction_choice", [False, True])
def test_dancing_cutlass_is_destroyed_on_turn_change_before_next_choice(destruction_choice):
    from dataclasses import replace
    from zz.effects import build_effect
    from tests.test_public_base_rules import choose_kind

    root = Path(__file__).resolve().parents[1]
    runner = ScenarioRunner(root / "tests/semantic_scenarios/pc04/red_05_01_04_00-positive.json", root)
    for call in runner.spec["setup"]:
        if call["payload"].get("cardId") == "red_06_01_04_00":
            call = {**call, "payload": {**call["payload"], "cardId": "colorless_02_02_01_00"}}
        response = runner._apply_setup(call)
        runner._apply_captures(response, call)
    for action in runner.spec["actions"]:
        runner._run_action(action)
    session, engine = runner.session, runner.session.engine
    opponent = engine.state.opponent
    cutlass = next(card for card in opponent.field if card.card.id == "colorless_02_02_01_00")
    assert engine.effective_bp(cutlass) == 300
    if destruction_choice:
        ally = put(engine, opponent, "white_03_01_04_00", AreaType.FIELD)
        on_destroy = build_effect("stat_modifier", EffectTiming.ON_DESTROY,
                                  target_kind="ally_minion", bp_delta=100)
        cutlass.card = replace(cutlass.card, effects=[*cutlass.card.effects, on_destroy])
    put(engine, opponent, "white_03_01_04_00", AreaType.DECK)
    result = choose_kind(session, "end_turn")
    assert result["error"] is None and cutlass in opponent.trash
    events = [event["type"] for event in result["animationEvents"]]
    if destruction_choice:
        assert session.prompt["choiceKind"] == "ally_minion"
        assert engine.state.step is Step.START and "draw" not in events
        option = next(option for option in session.prompt["options"] if option.get("cardIid") == ally.iid)
        result = session.choose(session.prompt["id"], option["id"])
        assert result["error"] is None and engine.state.step is Step.MANA
        events.extend(event["type"] for event in result["animationEvents"])
    assert events.index("turn_begin") < events.index("destroy") < events.index("draw")


def test_gentleman_only_offers_eligible_trash_cards():
    from tests.test_public_base_rules import choose_kind, lab

    session, owner = lab("purple_03_01_04_01", base_count=5)
    engine = session.engine
    owner.base.clear()
    for _ in range(2):
        put(engine, owner, "purple_00_00_04_00", AreaType.BASE)
    put(engine, owner, "purple_00_00_04_06", AreaType.BASE)
    legal = put(engine, owner, "white_02_01_04_02", AreaType.TRASH)
    expensive = put(engine, owner, "white_03_01_04_00", AreaType.TRASH)
    mana = put(engine, owner, "purple_00_00_04_06", AreaType.TRASH)
    source = next(card for card in owner.hand if card.card.id == "purple_03_01_04_01")
    session._prompt_main_action()
    assert choose_kind(session, "play_card", iid=source.iid)["error"] is None
    assert {option.get("cardIid") for option in session.prompt["options"]} == {legal.iid}
    assert session.choose(session.prompt["id"], session.prompt["options"][0]["id"])["error"] is None
    assert legal in owner.hand and expensive in owner.trash and mana in owner.trash


def test_darkwurm_destroys_actual_transform_abilities_without_destroying_itself():
    from dataclasses import replace
    from tests.test_pc03_live_regressions import setup_game

    _, engine, owner, opponent = setup_game()
    source = put(engine, owner, "purple_07_01_04_00", AreaType.FIELD)
    bearer = put(engine, owner, "white_03_01_04_00", AreaType.FIELD)
    brace = CardInstance(CARD_REGISTRY["white_00_00_04_07"], owner, iid=engine.state.allocate_iid(), area=AreaType.BLESSING)
    bearer.blessings.append(brace)
    printed = CARD_REGISTRY["white_02_01_04_02"]
    actual = put(engine, opponent, "blue_03_01_03_01", AreaType.FIELD)
    cited = put(engine, opponent, replace(printed, ability_jp="【召喚時】\n【変形時】を参照する。"), AreaType.FIELD)
    engine.triggers.emit(EffectTiming.ON_SUMMON, Context(controller=owner, source=source))
    engine.triggers.resolve_all()
    assert source in owner.field and cited in opponent.field
    assert actual in opponent.trash and bearer in owner.trash


@pytest.mark.parametrize("base_count", [0, 10])
def test_cathryn_places_purple_mana_before_drawing_on_force_destruction(base_count):
    from tests.test_pc03_live_regressions import setup_game

    session, engine, owner, opponent = setup_game()
    for _ in range(base_count):
        put(engine, owner, "blue_00_00_03_00", AreaType.BASE)
    for _ in range(2):
        put(engine, owner, "purple_05_01_04_00", AreaType.FIELD)
    attacker = put(engine, owner, "purple_03_01_04_01", AreaType.FIELD)
    drawn = put(engine, owner, "purple_01_01_04_00", AreaType.DECK)
    opponent.forces = [ForceInstance(F_CHIRON, opponent, life=1)]
    engine._damage_force(opponent.forces[0], 1, attacker, damage_kind="minion_dp")
    if base_count:
        assert drawn in owner.deck
        assert session.prompt["choiceKind"] == "ally_base"
        option = session.prompt["options"][0]
        result = session.choose(session.prompt["id"], option["id"])
        assert result["error"] is None and len(owner.base) == base_count
    else:
        result = session.state_dto()
    assert drawn in owner.hand
    placed = [card for card in owner.base if engine._mana_color_of(card) is Color.PURPLE]
    assert len(placed) == 1 and placed[0].card.type is CardType.MANA_TOKEN and not placed[0].rested
    events = result["animationEvents"]
    move = next(i for i, event in enumerate(events) if event["type"] == "zone_move" and event["card"]["iid"] == placed[0].iid)
    assert move < next(i for i, event in enumerate(events) if event["type"] == "draw")


@pytest.mark.parametrize("timing", ["summon", "attack"])
def test_beelzebeat_revives_at_field_capacity_and_reduces_free_cost(timing):
    from tests.test_public_base_rules import choose_kind, lab

    session, owner = lab("purple_07_01_04_02", zone="hand" if timing == "summon" else "field", base_count=8)
    engine = session.engine
    source = next(card for card in (*owner.field, *owner.hand) if card.card.id == "purple_07_01_04_02")
    while len(owner.field) < (4 if timing == "summon" else 5):
        put(engine, owner, "purple_01_01_04_00", AreaType.FIELD)
    revived = put(engine, owner, "purple_03_01_04_01", AreaType.TRASH)
    ineligible = put(engine, owner, "white_03_01_04_00", AreaType.TRASH)
    assert engine.effective_cost(owner, source) == {Color.PURPLE: 3}
    session._prompt_main_action()
    if timing == "summon":
        assert choose_kind(session, "play_card", iid=source.iid)["error"] is None
    else:
        target = engine.legal_attack_targets(source)[0]
        session._clear_prompt()
        session._declare_attack(source, target)
    assert {option.get("cardIid") for option in session.prompt["options"]} == {revived.iid}
    assert session.choose(session.prompt["id"], session.prompt["options"][0]["id"])["error"] is None
    assert session.prompt["choiceKind"] == "ally_minion"
    replacement = next(card for card in owner.field if card is not source)
    choice = next(option for option in session.prompt["options"] if option.get("cardIid") == replacement.iid)
    assert session.choose(session.prompt["id"], choice["id"])["error"] is None
    assert revived in owner.field and replacement in owner.trash and ineligible in owner.trash


@pytest.mark.parametrize("card_id,mana_id,expected_count", [
    ("red_06_01_04_00", "red_00_00_03_00", 1),
    ("colorless_05_01_04_00", "green_00_00_04_00", 2),
    ("yellow_08_01_04_00", "yellow_00_00_04_00", 1),
])
def test_generated_and_deck_minions_use_field_replacement(card_id, mana_id, expected_count):
    from tests.test_public_base_rules import choose_kind, lab

    session, owner = lab(card_id, base_count=8)
    engine = session.engine
    if card_id == "colorless_05_01_04_00":
        owner.base.clear()
        for _ in range(8):
            engine.place_generated_colorless_mana(owner)
    for _ in range(2):
        put(engine, owner, mana_id, AreaType.BASE)
    for _ in range(4):
        put(engine, owner, "white_03_01_04_00", AreaType.FIELD)
    source = next(card for card in owner.hand if card.card.id == card_id)
    from_deck = put(engine, owner, "green_08_01_04_00", AreaType.DECK) if card_id.startswith("yellow") else None
    session._prompt_main_action()
    assert choose_kind(session, "play_card", iid=source.iid)["error"] is None
    if from_deck is not None:
        assert session.prompt["choiceKind"] == "top1_card"
        assert session.choose(session.prompt["id"], session.prompt["options"][0]["id"])["error"] is None
    assert session.prompt["choiceKind"] == "ally_minion"
    assert session.prompt["requiredTargetCount"] == expected_count
    chosen = [option["id"] for option in session.prompt["options"][:expected_count]]
    assert session.choose(session.prompt["id"], chosen[0], {"selectedOptionIds": chosen})["error"] is None
    assert len(owner.field) == 5
    if from_deck is not None:
        assert from_deck in owner.field
    else:
        assert sum(card.card.is_token for card in owner.field) == expected_count


def test_grand_sagitto_nova_counts_blue_minions_for_cost_reduction():
    engine, owner, _ = game()
    source = put(engine, owner, "colorless_12_02_04_00", AreaType.HAND)
    blue = put(engine, owner, "blue_03_01_04_00", AreaType.FIELD)
    blue.rested = True
    assert engine.effective_cost(owner, source) == {Color.COLORLESS: 11}


@pytest.mark.parametrize("can_sacrifice", [True, False])
def test_asklepiooze_only_offers_trash_recovery_after_a_legal_sacrifice(can_sacrifice):
    from tests.test_public_base_rules import choose_kind, lab

    card_id = "purple_09_01_04_00"
    session, owner = lab(card_id, zone="field", base_count=5)
    engine = session.engine
    source = next(card for card in owner.field if card.card.id == card_id)
    owner.field[:] = [source]
    sacrifice = put(engine, owner, "white_03_01_04_00", AreaType.FIELD) if can_sacrifice else None
    recovery = put(engine, owner, "white_03_01_04_02", AreaType.TRASH)
    mana = put(engine, owner, "colorless_00_00_04_03", AreaType.BASE)
    session._prompt_main_action()
    assert choose_kind(session, "bless", mana_iid=mana.iid, target_iid=source.iid)["error"] is None
    if sacrifice is None:
        assert session.prompt["kind"] == "main_action"
        assert recovery in owner.trash
        return

    assert session.prompt["choiceKind"] == "other_ally_minion"
    assert [option["cardIid"] for option in session.prompt["options"]] == [sacrifice.iid]
    assert session.choose(session.prompt["id"], session.prompt["options"][0]["id"])["error"] is None
    assert session.prompt["choiceKind"] == "trash_minion"
    assert [option["cardIid"] for option in session.prompt["options"]] == [recovery.iid]
    assert session.choose(session.prompt["id"], session.prompt["options"][0]["id"])["error"] is None
    assert recovery in owner.hand and sacrifice in owner.trash


@pytest.mark.parametrize("third_kind", ["field_minion", "swapped_token"])
def test_pendragon_counts_field_minion_and_swapped_purple_mana_on_deploy(third_kind):
    from zz.ai import PassOnlyPolicy
    from zz.enums import CardType, Step
    from zz.model import Card

    engine, owner, opponent = game()
    engine.set_policies(PassOnlyPolicy(), PassOnlyPolicy())
    engine.state.step = Step.MANA
    put(engine, owner, "purple_00_00_04_07", AreaType.BASE)
    if third_kind == "field_minion":
        put(engine, owner, "purple_01_01_04_01", AreaType.BASE)
    else:
        token_card = Card(id="mana_token", name_jp="無色マナ", name_en="Colorless Mana", type=CardType.MANA_TOKEN, cost={})
        token = CardInstance(token_card, owner, iid=engine.state.allocate_iid(), area=AreaType.BASE)
        token.mana_color_override = Color.PURPLE
        owner.base.append(token)
    pendragon = put(engine, owner, "purple_00_00_04_06", AreaType.HAND)
    put(engine, owner, "purple_00_00_04_07", AreaType.DECK)
    enemy = put(engine, opponent, "purple_01_01_04_01", AreaType.FIELD)
    hand_before = len(owner.hand)

    engine.play_to_base(pendragon)

    assert pendragon in owner.base
    assert enemy in opponent.trash
    assert len(owner.hand) == hand_before
