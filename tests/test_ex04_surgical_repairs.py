"""Targeted regressions for the EX04 surgical repair round."""

from __future__ import annotations

import random

import pytest

from zz.effects import EffectSpec, EffectTiming
from zz.engine import Engine
from zz.enums import AreaType, CardType, Color, Side
from zz.ex04_cards._shard2_local import grant_instance_effect, protect_self_from_opponent_destroy
from zz.forces import ALL_FORCES
from zz.model import Card, CardInstance, ForceInstance, GameState, Player


def _engine() -> tuple[Engine, Player, Player]:
    p1 = Player(name="P1", side=Side.P1, is_first_player=True)
    p2 = Player(name="P2", side=Side.P2)
    p1.forces = [ForceInstance(force=ALL_FORCES["force_sho"], owner=p1, life=2, rested=True)]
    p2.forces = [ForceInstance(force=ALL_FORCES["force_sho"], owner=p2, life=2, rested=True)]
    engine = Engine(GameState(players=[p1, p2]), rng=random.Random(2026))
    engine.state.turn = 2
    return engine, p1, p2


def _minion(owner: Player, card_id: str, *, dp: int = 1) -> CardInstance:
    card = Card(
        id=card_id,
        name_jp=card_id,
        name_en=card_id,
        type=CardType.F_MINION,
        cost={Color.COLORLESS: 1},
        bp=100,
        dp=dp,
        printed_color=Color.WHITE,
        race_jp="仮面",
    )
    ci = CardInstance(card=card, owner=owner, area=AreaType.FIELD, rested=False, summoning_sickness=False)
    owner.field.append(ci)
    return ci


class _FirstTarget:
    def choose_target(self, _engine, _kind, _min_n, _max_n, eligible):
        return [eligible[0]] if eligible else []


def test_assault_hopper_destroy_immunity_is_own_turn_only() -> None:
    engine, p1, _p2 = _engine()
    hopper = _minion(p1, "white_06_01_EX04_00")
    engine.state.active_idx = 0
    assert protect_self_from_opponent_destroy(hopper, hopper, "destroy", engine.state) is True
    engine.state.active_idx = 1
    assert protect_self_from_opponent_destroy(hopper, hopper, "destroy", engine.state) is False
    assert protect_self_from_opponent_destroy(hopper, hopper, "select", engine.state) is False


def test_turn_grant_does_not_survive_turn_end_or_zone_reset() -> None:
    engine, p1, _p2 = _engine()
    host = _minion(p1, "white_04_02_host")
    original = host.card
    grant_instance_effect(
        host,
        EffectSpec(EffectTiming.ON_BATTLE_WIN, lambda *_args: None, official_effect="refresh"),
        ability_note="refresh",
        duration="turn",
    )
    assert host.card is not original
    assert any(effect.official_effect == "refresh" for effect in host.card.effects)
    engine._restore_ex04_turn_grants()
    assert host.card is original
    assert "turn:ex04_granted_card_overlay" not in host.flags


def test_field_grant_is_cleared_on_zone_reset_and_not_at_turn_end() -> None:
    engine, p1, _p2 = _engine()
    host = _minion(p1, "white_09_01_host")
    original = host.card
    host.flags.add("ex04_zero_two_win_damage")
    grant_instance_effect(
        host,
        EffectSpec(EffectTiming.ON_BATTLE_WIN, lambda *_args: None, official_effect="damage"),
        ability_note="damage",
        duration="field",
    )
    engine._restore_ex04_turn_grants()
    assert host.card is not original
    engine._reset_card_zone_state(host)
    assert host.card is original
    assert "ex04_zero_two_win_damage" not in host.flags
    assert "ex04_granted_card_overlay" not in host.flags


def test_tajadol_attack_debuff_is_permanent_and_spares_printed_zero_dp() -> None:
    from zz.ex04_cards.blue_06_01_EX04_00 import _debuff

    engine, p1, p2 = _engine()
    engine.set_policies(_FirstTarget(), _FirstTarget())
    attacker = _minion(p1, "blue_06_01_EX04_00")
    zero = _minion(p2, "zero_dp", dp=0)
    printed = _minion(p2, "printed_dp", dp=1)
    zero.card.bp = 1000
    printed.card.bp = 1000
    printed.permanent_dp_mod = -1
    ctx = type("Ctx", (), {"source": attacker})()
    p2.field.remove(printed)
    _debuff(attacker, engine.state, ctx)
    assert zero.permanent_dp_mod == 0
    assert printed.permanent_dp_mod == -1
    p2.field.remove(zero)
    p2.field.append(printed)
    _debuff(attacker, engine.state, ctx)
    assert printed.permanent_dp_mod == -1
    assert printed.permanent_bp_mod == -300


def test_field_grant_survives_turn_grant_cleanup() -> None:
    engine, p1, _p2 = _engine()
    for order in (("field", "turn"), ("turn", "field")):
        host = _minion(p1, f"grant-{order[0]}-{order[1]}")
        original = host.card
        specs = {
            "field": EffectSpec(EffectTiming.ON_BATTLE_WIN, lambda *_args: None, official_effect="field-damage"),
            "turn": EffectSpec(EffectTiming.ON_BATTLE_WIN, lambda *_args: None, official_effect="turn-refresh"),
        }
        for duration in order:
            grant_instance_effect(host, specs[duration], ability_note=duration, duration=duration)
        assert any(effect.official_effect == "field-damage" for effect in host.card.effects)
        assert any(effect.official_effect == "turn-refresh" for effect in host.card.effects)
        engine._restore_ex04_turn_grants()
        texts = [effect.official_effect for effect in host.card.effects]
        assert "field-damage" in texts
        assert "turn-refresh" not in texts
        assert host.card is not original
        engine._reset_card_zone_state(host)
        assert host.card is original
        assert not hasattr(host, "_ex04_granted_entries")


class _NamedTarget:
    def __init__(self, target: CardInstance) -> None:
        self.target = target
        self.field_replacement = False

    def choose_target(self, _engine, kind, _min_n, _max_n, eligible):
        if kind == "ally_minion":
            self.field_replacement = True
            raise AssertionError("spurious field replacement")
        if self.target in eligible:
            return [self.target]
        return [eligible[0]] if eligible else []


def test_luna_trigger_replaces_a_full_base() -> None:
    from zz.engine import BASE_CAP
    from zz.enums import Keyword
    from zz.ex04_cards.green_04_01_EX04_00 import _place_then_shuffle

    engine, p1, _p2 = _engine()
    source = _minion(p1, "green_04_01_EX04_00")
    occupants = []
    for index in range(BASE_CAP):
        mana = Card(
            id=f"mana-{index}",
            name_jp="マナ",
            name_en="Mana",
            type=CardType.MANA_TOKEN,
            cost={},
        )
        ci = CardInstance(card=mana, owner=p1, area=AreaType.BASE)
        p1.base.append(ci)
        occupants.append(ci)
    belt = Card(
        id="green_belt",
        name_jp="belt",
        name_en="belt",
        type=CardType.B_MINION,
        cost={},
        printed_color=Color.GREEN,
        race_jp="アイテム|仮面",
        keywords=[Keyword.KAGO],
    )
    incoming = CardInstance(card=belt, owner=p1, area=AreaType.DECK)
    p1.deck.append(incoming)
    policy = _NamedTarget(occupants[0])
    engine.set_policies(policy, policy)
    _place_then_shuffle(source, engine.state, type("Ctx", (), {"source": source})())
    assert incoming in p1.base
    assert incoming.rested is True
    assert occupants[0] not in p1.base
    assert len(p1.base) == BASE_CAP


def test_nazca_full_field_token_follows_a_successful_destroy() -> None:
    import zz.ex04  # noqa: F401
    from zz.engine import FIELD_CAP
    from zz.ex04 import EX04_ROWS_BY_ID
    from zz.ex04_cards.purple_05_01_EX04_00 import CARD_ID, TOKEN_ID, build_card
    from zz.web.session import GameSession

    engine, p1, p2 = _engine()
    card = build_card(EX04_ROWS_BY_ID[CARD_ID])
    assert all(not effect.params.get("creates_one_field_minion") for effect in card.effects)
    assert all(effect.params.get("announcement_group") == "ex04_nazca_token" for effect in card.effects)
    session = GameSession.__new__(GameSession)
    session.engine = engine
    source = _minion(p1, CARD_ID)
    ally = _minion(p1, "ally-cost-1")
    while len(p1.field) < FIELD_CAP:
        _minion(p1, f"filler-{len(p1.field)}")
    needed = GameSession._field_replacements_needed_for_effect(
        session, p1, {"effect": card.effects[0], "source": source}, [ally],
    )
    assert needed == 0
    policy = _NamedTarget(ally)
    engine.set_policies(policy, policy)
    card.effects[0].fn(source, engine.state, type("Ctx", (), {"source": source})())
    engine.triggers.resolve_all()
    assert policy.field_replacement is False
    assert ally not in p1.field
    assert sum(ci.card.id == TOKEN_ID for ci in p1.field) == 1
    assert len(p1.field) == FIELD_CAP

    enemy = _minion(p2, "warded")
    enemy.card.effect_protection = lambda protector, target, operation, _state: (
        protector is target and operation == "destroy"
    )
    while len(p1.field) < FIELD_CAP:
        _minion(p1, f"pad-{len(p1.field)}")
    before = len(p1.field)
    policy = _NamedTarget(enemy)
    engine.set_policies(policy, policy)
    card.effects[0].fn(source, engine.state, type("Ctx", (), {"source": source})())
    engine.triggers.resolve_all()
    assert policy.field_replacement is False
    assert enemy in p2.field
    assert sum(ci.card.id == TOKEN_ID for ci in p1.field) == 1
    assert len(p1.field) == before


@pytest.mark.parametrize("pack", ["EX04", "EX04c"])
@pytest.mark.parametrize("own_count", [0, 1, 2])
def test_thouser_draws_once_for_own_tokens_even_when_they_vanish(pack: str, own_count: int) -> None:
    import zz.ex04  # noqa: F401
    from zz.cards import CARD_REGISTRY
    from zz.model import Context

    engine, owner, opponent = _engine()
    thouser = CardInstance(card=CARD_REGISTRY[f"yellow_06_01_{pack}_01"], owner=owner, area=AreaType.FIELD)
    owner.field.append(thouser)
    token = CARD_REGISTRY[f"yellow_02_03_{pack}_00"]
    tokens = [engine.create_token(p, token) for p in [opponent] + [owner] * own_count]
    cards = [CardInstance(card=CARD_REGISTRY["yellow_03_01_EX04_00"], owner=owner, area=AreaType.DECK)
             for _ in range(2)]
    owner.deck.extend(cards)
    engine._resolve_source_effects(thouser, EffectTiming.ON_SUMMON, Context(controller=owner, source=thouser))
    engine.triggers.resolve_all()

    drawn = 1 if own_count else 0
    assert owner.hand == cards[:drawn]
    assert owner.deck == cards[drawn:]
    assert not opponent.deck
    assert all(ci.area is AreaType.REMOVED and ci not in ci.owner.removed for ci in tokens)


def test_ex04c_prints_share_rules_and_deck_limit_but_keep_their_own_faces() -> None:
    from zz.cards import CARD_REGISTRY
    from zz.decks import is_user_deck_card_id, validate_user_deck_recipe
    from zz.ex04 import EX04_CARD_IDS
    from zz.web.assets import AssetIndex
    from zz.web.catalog import catalog_dto

    catalog = {row["id"]: row for row in catalog_dto(AssetIndex(None))["cards"]}
    for original in EX04_CARD_IDS:
        variant = original.replace("_EX04_", "_EX04c_")
        a, b = CARD_REGISTRY[original], CARD_REGISTRY[variant]
        assert a.name_jp != b.name_jp
        assert [e.fn for e in a.effects] == [e.fn for e in b.effects]
        if a.is_token:
            assert b.is_token and not is_user_deck_card_id(variant) and variant not in catalog
            continue
        assert catalog[variant]["filterValues"]["series"] == ["EX:04 HEROIC_MASQUERADE"]
        assert catalog[variant]["nameJp"] == b.name_jp
        assert catalog[original]["copyIdentity"] == catalog[variant]["copyIdentity"]
        assert catalog[original]["maxCopies"] == catalog[variant]["maxCopies"] == 3
        validate_user_deck_recipe({original: 2, variant: 1, "red_00_01_00_00": 37})
        with pytest.raises(ValueError, match="at most 3 copies combined"):
            validate_user_deck_recipe({original: 2, variant: 2, "red_00_01_00_00": 36})


def test_claydoll_recovers_the_other_print_from_trash() -> None:
    import zz.ex04  # noqa: F401
    from zz.cards import CARD_REGISTRY
    from zz.model import Context

    engine, owner, _ = _engine()
    source = CardInstance(CARD_REGISTRY["purple_03_01_EX04c_00"], owner, area=AreaType.TRASH)
    other = CardInstance(CARD_REGISTRY["purple_03_01_EX04_00"], owner, area=AreaType.TRASH)
    owner.trash.extend([other, source])
    ctx = Context(controller=owner, source=source)
    destroy, end = source.card.effects
    destroy.fn(source, engine.state, ctx)
    assert end.condition(source, engine.state, ctx)
    end.fn(source, engine.state, ctx)
    assert other in owner.hand and owner.trash == [source]


def test_ex04c_summon_creates_the_corresponding_guardian_tokens() -> None:
    import zz.ex04  # noqa: F401
    from zz.cards import CARD_REGISTRY
    from zz.model import Context

    engine, owner, _ = _engine()
    source = CardInstance(CARD_REGISTRY["yellow_06_01_EX04c_00"], owner, area=AreaType.FIELD)
    owner.field.append(source)
    engine._resolve_source_effects(source, EffectTiming.ON_SUMMON, Context(controller=owner, source=source))
    engine.triggers.resolve_all()
    assert [ci.card.id for ci in owner.field if ci.card.is_token] == ["yellow_02_03_EX04c_00"] * 2


@pytest.mark.parametrize("ark_attacks,bonus,lethal,extra_target", [
    (True, 0, False, False),     # Yuuki wins and is a legal target.
    (True, 100, False, False),   # Equal BP, no survivor.
    (False, 100, False, True),   # Ark blocks, another legal target survives.
    (True, 0, True, False),      # Death Blow removes the winner as well.
    (True, 0, True, True),
])
def test_ark_only_offers_survivors_after_battling_transformed_yuuki(
    ark_attacks, bonus, lethal, extra_target,
) -> None:
    from zz.cards import CARD_REGISTRY
    from zz.enums import Keyword
    from zz.web.debug_tools import setup_debug_fixed_board, setup_debug_lab
    from zz.web.session import GameSession

    session = GameSession(seed=9123, mode="debug-card-lab")
    setup_debug_lab(session, "yellow_07_02_02c_00", zone="field", compact_board=True,
                    player_forces=[], opponent_forces=[])
    engine = session.engine
    yellow, neutral = engine.state.players
    yuuki = yellow.field[0]

    def place(owner, card_id, area=AreaType.FIELD):
        ci = CardInstance(CARD_REGISTRY[card_id], owner, iid=engine.state.allocate_iid(),
                          area=area, summoning_sickness=False)
        (owner.field if area is AreaType.FIELD else owner.base).append(ci)
        return ci

    def choose(**fields):
        option = next(o for o in session.prompt["options"] if all(o.get(k) == v for k, v in fields.items()))
        result = session.choose(session.prompt["id"], option["id"])
        assert not result["error"]

    mana = place(yellow, "yellow_00_01_02_00", AreaType.BASE)
    ark = place(neutral, "colorless_08_01_EX04c_00")
    survivor = place(yellow, "white_05_01_EX04c_00") if extra_target else None
    yellow.movement_right_count = 1
    setup_debug_fixed_board(session, preserve_board=True)
    choose(kind="bless", target_iid=yuuki.iid, iid=mana.iid)
    assert yuuki.card.id == "yellow_07_02_02c_1"
    ark.permanent_bp_mod = bonus
    if lethal:
        ark.extra_keywords.append(Keyword.DEATH_BLOW)
    yuuki.summoning_sickness = False
    setup_debug_fixed_board(session, active_side="P2" if ark_attacks else "P1", preserve_board=True)
    attacker, blocker = (ark, yuuki) if ark_attacks else (yuuki, ark)
    choose(kind="attack", attacker_iid=attacker.iid)
    choose(kind="player")
    choose(kind="flash_pass")
    choose(kind="flash_pass")
    choose(kind="blocker", cardIid=blocker.iid)

    assert ark in neutral.trash
    if bonus or lethal:
        assert yuuki in yellow.trash
    else:
        assert yuuki in yellow.field
        survivor = yuuki
    if survivor is None:
        assert session.prompt["kind"] == "main_action"
        return
    assert session.prompt["kind"] == "effect_target"
    assert [o["cardIid"] for o in session.prompt["options"]] == [survivor.iid]
    choose(cardIid=survivor.iid)
    assert survivor in yellow.removed
    assert [ci.card.id for ci in neutral.field] == [survivor.card.id]


def test_direct_minion_battle_removes_both_equal_bp_cards_before_ark_can_copy() -> None:
    import zz.ex04  # noqa: F401
    from zz.cards import CARD_REGISTRY
    from zz.enums import AttackTargetKind
    from zz.model import AttackTarget

    engine, owner, opponent = _engine()
    engine.set_policies(_FirstTarget(), _FirstTarget())
    attacker = CardInstance(CARD_REGISTRY["blue_07_01_EX04c_00"], owner,
                            iid=engine.state.allocate_iid(), area=AreaType.FIELD)
    ark = CardInstance(CARD_REGISTRY["colorless_08_01_EX04c_00"], opponent,
                       iid=engine.state.allocate_iid(), area=AreaType.FIELD)
    owner.field.append(attacker)
    opponent.field.append(ark)
    engine.resolve_attack_after_flash(attacker, AttackTarget(AttackTargetKind.MINION, ark), block_declared=True)
    assert attacker in owner.trash and ark in opponent.trash
    assert not owner.removed and not opponent.field
