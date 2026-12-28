from __future__ import annotations

import csv
import json
import random
from pathlib import Path
from typing import Any

import pytest

import zz.decks  # noqa: F401
from tools import normalize_japanese_card_text as norm
from zz.ai import PassOnlyPolicy
from zz.cards import CARD_REGISTRY
from zz.effects import EffectSpec, EffectTiming, build_effect, effect_target_filter
from zz.engine import BASE_CAP, FIELD_CAP, Engine, GameOver, IllegalActionError
from zz.enums import AreaType, AttackTargetKind, CardType, Color, Keyword, Phase, Side, Step, TriggerTiming
from zz.ex04 import EX04C_CARD_IDS, EX04_CARD_IDS, EX04_REGISTERED_IDS, EX04_ROWS_BY_ID, discover_ex04_card_modules
from zz.ex04_helpers import (
    blessing_host,
    clone_effect_for_copied_morph,
    has_all_races,
    has_morph_trigger,
    has_summon_or_morph_trigger,
    make_morph_effect_spec,
    refresh_self_on_morph_spec,
    register_damage_morph,
    register_retreat_rested,
    register_trash_return_on_morph,
)
from zz.forces import ALL_FORCES
from zz.model import Action, AttackTarget, Card, CardInstance, Context, ForceInstance, GameState, Player, Trigger
from zz.multiplayer.actions import CHOOSE_PROMPT_OPTION, SubmittedAction
from zz.multiplayer.match import AuthoritativeMatch, InitialMatchSpec
from zz.web.catalog import AssetIndex
from zz.web.session import GameSession


ROOT = Path(__file__).resolve().parent.parent


class _QueuePolicy(PassOnlyPolicy):
    def __init__(self) -> None:
        self._targets: list[Any] = []
        self.blocker_choice: CardInstance | None = None

    def queue_targets(self, targets: list[Any]) -> None:
        self._targets.extend(targets)

    def choose_target(self, engine, kind, min_n, max_n, eligible):
        picked: list[Any] = []
        remaining = list(eligible)
        while self._targets and len(picked) < max_n:
            candidate = self._targets.pop(0)
            if candidate in remaining:
                picked.append(candidate)
                remaining.remove(candidate)
        while len(picked) < min_n and remaining:
            picked.append(remaining.pop(0))
        return picked

    def choose_blocker(self, engine, attacker, blockers):
        if self.blocker_choice in blockers:
            return self.blocker_choice
        return None


def _make_engine(seed: int = 2026) -> tuple[Engine, Player, Player, _QueuePolicy, _QueuePolicy]:
    p1 = Player(name="P1", side=Side.P1, is_first_player=True)
    p2 = Player(name="P2", side=Side.P2)
    p1.forces = [ForceInstance(force=ALL_FORCES["force_sho"], owner=p1, life=2, rested=True)]
    p2.forces = [ForceInstance(force=ALL_FORCES["force_sho"], owner=p2, life=2, rested=True)]
    engine = Engine(GameState(players=[p1, p2]), rng=random.Random(seed))
    pol1, pol2 = _QueuePolicy(), _QueuePolicy()
    engine.set_policies(pol1, pol2)
    engine.state.turn = 2
    engine.state.active_idx = 0
    engine.state.phase = Phase.MAIN
    engine.state.step = Step.MAIN
    return engine, p1, p2, pol1, pol2


def _make_card(
    card_id: str,
    *,
    name_jp: str | None = None,
    card_type: CardType = CardType.F_MINION,
    color: Color = Color.BLUE,
    cost: dict[Color, int] | None = None,
    bp: int = 400,
    dp: int = 1,
    race_jp: str = "仮面",
    keywords: list[Keyword] | None = None,
    effects: list[EffectSpec] | None = None,
    triggers: list[Trigger] | None = None,
    is_token: bool = False,
) -> Card:
    return Card(
        id=card_id,
        name_jp=name_jp or card_id,
        name_en=card_id,
        type=card_type,
        cost=dict(cost or {Color.COLORLESS: 2}),
        bp=bp,
        dp=dp,
        printed_color=color,
        mana_color=color if card_type is CardType.B_MINION else None,
        race_jp=race_jp,
        keywords=list(keywords or []),
        effects=list(effects or []),
        triggers=list(triggers or []),
        flash_timing_ok=(card_type is CardType.MAGIC),
        main_timing_ok=(card_type is CardType.MAGIC),
        is_token=is_token,
        deck_buildable=not is_token,
    )


def _add_base_mana(player: Player, count: int, color: Color = Color.BLUE, *, rested: bool = False) -> list[CardInstance]:
    items: list[CardInstance] = []
    engine = player  # caller allocates via Engine state
    del engine
    return items


def _populate_base_mana(engine: Engine, player: Player, count: int, *, rested: bool = False, color: Color = Color.BLUE) -> list[CardInstance]:
    added: list[CardInstance] = []
    for idx in range(count):
        ci = CardInstance(
            card=_make_card(f"mana_{player.side.name}_{idx}", card_type=CardType.MANA_TOKEN, color=color, cost={}),
            owner=player,
            iid=engine.state.allocate_iid(),
            area=AreaType.BASE,
            rested=rested,
        )
        ci.mana_color_override = color
        player.base.append(ci)
        added.append(ci)
    return added


def test_ex04_cohort_strict_68_and_auto_discovery_deterministic() -> None:
    with (ROOT / "data/official_cardlist.tsv").open("r", encoding="utf-8-sig", newline="") as f:
        cohort_ids = [r["image_id"].strip() for r in csv.DictReader(f, delimiter="\t") if r["pack_jp_official"] == "EX:04 KAMEN RIDER"]
    assert len(cohort_ids) == 68
    assert len(set(cohort_ids)) == 68
    assert set(EX04_CARD_IDS) == set(cohort_ids)
    assert set(EX04_ROWS_BY_ID) == set(cohort_ids)
    assert not any("_EX04c_" in cid for cid in EX04_CARD_IDS)
    variants = {cid.replace("_EX04_", "_EX04c_") for cid in cohort_ids}
    assert set(EX04C_CARD_IDS) == variants == {cid for cid in CARD_REGISTRY if "_EX04c_" in cid}

    discovered = discover_ex04_card_modules()
    assert discovered == tuple(sorted(discovered))
    assert discovered == EX04_REGISTERED_IDS
    assert set(("blue_04_01_EX04_00", "blue_00_00_EX04_02")).issubset(set(discovered))

    type_counts: dict[str, int] = {}
    for cid in cohort_ids:
        t = EX04_ROWS_BY_ID[cid]["card_type"]
        type_counts[t] = type_counts.get(t, 0) + 1
    assert type_counts == {"field_minion": 50, "base_minion": 9, "magic": 6, "token_minion": 3}


def test_ex04_verified_faces_synced_and_corruptions_fixed() -> None:
    with (ROOT / "data/card_ability_face_verified.tsv").open("r", encoding="utf-8-sig", newline="") as f:
        verified = {r["image_id"].strip(): r for r in csv.DictReader(f, delimiter="\t") if "_EX04_" in r["image_id"]}
    with (ROOT / "data/cards_bilingual_v4.tsv").open("r", encoding="utf-8-sig", newline="") as f:
        bilingual = {r["image_id"].strip(): r for r in csv.DictReader(f, delimiter="\t") if "_EX04_" in r["image_id"]}

    assert set(verified) == set(EX04_CARD_IDS)
    assert set(bilingual) == set(EX04_CARD_IDS)
    for cid in EX04_CARD_IDS:
        text = norm.normalize_text(verified[cid]["ability_jp"])
        assert not norm.integrity_findings(text), (cid, text)
        assert bilingual[cid]["ability_jp"] == text
        assert EX04_ROWS_BY_ID[cid]["ability_jp"] == text
        color = (bilingual[cid].get("attribute") or bilingual[cid]["color"]).upper()
        assert (ROOT / "asserts/ZENONZARD_CARDLIST" / color / f"{cid}.png").is_file()

    assert "加護：青＋「仮面」" in bilingual["blue_00_00_EX04_00"]["ability_jp"]
    assert "に変身する" in bilingual["blue_00_00_EX04_00"]["ability_jp"]
    assert "貫通" in bilingual["green_05_01_EX04_00"]["ability_jp"]
    assert "奪命" in bilingual["purple_02_01_EX04_00"]["ability_jp"]
    assert "襲撃" in bilingual["red_06_01_EX04_00"]["ability_jp"]
    assert "飛来" in bilingual["yellow_05_01_EX04_00"]["ability_jp"]
    assert "クレイドール・ドーパント" in bilingual["purple_03_01_EX04_00"]["ability_jp"]
    assert "マジックの効果" in bilingual["white_00_00_EX04_00"]["ability_jp"]
    assert "ミニオン・トークン" in bilingual["purple_01_03_EX04_00"]["ability_jp"]
    assert "ミニオン・トークン" in bilingual["red_01_03_EX04_00"]["ability_jp"]


def test_morph_eligibility_filters_cost_color_races_and_zones() -> None:
    engine, p1, p2, pol1, _pol2 = _make_engine()
    host = CardInstance(card=_make_card("host", color=Color.COLORLESS), owner=p1, iid=engine.state.allocate_iid(), area=AreaType.FIELD)
    p1.field.append(host)
    # 4 base mana (2 rested + 2 active) -> cost <= 4 qualifies; cost 5 does not.
    _populate_base_mana(engine, p1, 2, rested=False)
    _populate_base_mana(engine, p1, 2, rested=True)

    exact_4 = CardInstance(
        card=_make_card("c_cost4", color=Color.COLORLESS, cost={Color.COLORLESS: 4}, race_jp="仮面|ソルジャー"),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.DECK,
    )
    too_costly_5 = CardInstance(
        card=_make_card("c_cost5", color=Color.COLORLESS, cost={Color.COLORLESS: 5}, race_jp="仮面|ソルジャー"),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.DECK,
    )
    missing_soldier = CardInstance(
        card=_make_card("c_mask_only", color=Color.COLORLESS, cost={Color.COLORLESS: 1}, race_jp="仮面"),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.DECK,
    )
    wrong_color = CardInstance(
        card=_make_card("c_blue", color=Color.BLUE, cost={Color.BLUE: 1, Color.COLORLESS: 1}, race_jp="仮面|ソルジャー"),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.DECK,
    )
    base_minion_in_deck = CardInstance(
        card=_make_card("c_base", card_type=CardType.B_MINION, color=Color.COLORLESS, cost={}, race_jp="仮面|ソルジャー"),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.DECK,
    )
    magic_in_deck = CardInstance(
        card=_make_card("c_magic", card_type=CardType.MAGIC, color=Color.COLORLESS, cost={Color.COLORLESS: 1}, race_jp=""),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.DECK,
    )
    in_hand = CardInstance(
        card=_make_card("c_hand", color=Color.COLORLESS, cost={Color.COLORLESS: 1}, race_jp="仮面|ソルジャー"),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.HAND,
    )
    opp_deck = CardInstance(
        card=_make_card("c_opp", color=Color.COLORLESS, cost={Color.COLORLESS: 1}, race_jp="仮面|ソルジャー"),
        owner=p2,
        iid=engine.state.allocate_iid(),
        area=AreaType.DECK,
    )
    p1.deck.extend([exact_4, too_costly_5, missing_soldier, wrong_color, base_minion_in_deck, magic_in_deck])
    p1.hand.append(in_hand)
    p2.deck.append(opp_deck)

    eligible = engine.eligible_morph_deck_targets(p1, colors=(Color.COLORLESS,), races=("仮面", "ソルジャー"))
    assert eligible == [exact_4]

    # Mandatory no-target morph does not consume once-per-turn limit
    assert engine.morph_from_deck(host, colors=(Color.RED,), races=("仮面",), optional=False) is None
    assert engine.can_morph_minion(p1, host)

    # Reject illegal direct candidate
    illegal_error_raised = False
    try:
        engine.morph_from_deck(host, too_costly_5, colors=(Color.COLORLESS,), races=("仮面", "ソルジャー"))
    except IllegalActionError:
        illegal_error_raised = True
    assert illegal_error_raised

    # Valid swap moves real instance into slot and returns host to shuffled deck
    pol1.queue_targets([exact_4])
    swapped = engine.morph_from_deck(host, colors=(Color.COLORLESS,), races=("仮面", "ソルジャー"))
    assert swapped is exact_4
    assert p1.field == [exact_4]
    assert host in p1.deck
    assert exact_4 not in p1.deck


def test_morph_inherits_state_and_blessings_clears_extras_keeps_slot_on_full_field_and_no_phantom_events() -> None:
    engine, p1, p2, pol1, _pol2 = _make_engine()
    _populate_base_mana(engine, p1, 6, color=Color.BLUE)

    # Continuous external aura (Enemy -100 BP) should apply to morphed card dynamically
    aura_enemy = CardInstance(card=_make_card("aura_enemy", color=Color.WHITE), owner=p2, iid=engine.state.allocate_iid(), area=AreaType.FIELD)
    aura_enemy.card.aura = lambda src, tgt, _st: (-100, 0) if tgt.owner is not src.owner and tgt.area is AreaType.FIELD else (0, 0)
    p2.field.append(aura_enemy)

    emitted_events: list[tuple[EffectTiming, Any]] = []
    for tracked_timing in (
        EffectTiming.ON_MORPH,
        EffectTiming.ON_TRANSFORM,
        EffectTiming.ON_SUMMON,
        EffectTiming.ON_DESTROY,
        EffectTiming.ON_MOVE_TO_FIELD,
        EffectTiming.MOVE_TO_BASE,
        EffectTiming.ON_BLESS,
        EffectTiming.ON_ENTER_FIELD,
    ):
        def _recorder(source, _state, ctx, t=tracked_timing):
            emitted_events.append((t, ctx.source))

        # Attach listener on an immortal observer on p1 field after slot setup
    observer = CardInstance(
        card=_make_card(
            "observer",
            color=Color.BLUE,
            effects=[
                EffectSpec(
                    timing,
                    lambda s, st, c, t=timing: emitted_events.append((t, c.source)),
                    condition=lambda s, st, c: s.area is AreaType.FIELD,
                    active_areas=(AreaType.FIELD,),
                    official_effect="record",
                    official_timing="常時",
                )
                for timing in (
                    EffectTiming.ON_MORPH,
                    EffectTiming.ON_TRANSFORM,
                    EffectTiming.ON_SUMMON,
                    EffectTiming.ON_DESTROY,
                    EffectTiming.ON_MOVE_TO_FIELD,
                    EffectTiming.MOVE_TO_BASE,
                    EffectTiming.ON_BLESS,
                    EffectTiming.ON_ENTER_FIELD,
                )
            ],
        ),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.FIELD,
    )
    blessing_card = CardInstance(
        card=_make_card("blessing", card_type=CardType.B_MINION, color=Color.BLUE, cost={}, bp=200, dp=0),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.BLESSING,
    )
    host = CardInstance(
        card=_make_card("host_old", color=Color.BLUE, cost={Color.BLUE: 1, Color.COLORLESS: 1}, bp=300, dp=1),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.FIELD,
        rested=True,
        summoning_sickness=False,
        blessings=[blessing_card],
    )
    host.bp_mod = 500
    host.dp_mod = 2
    host.permanent_bp_mod = 300
    host.permanent_dp_mod = 1
    host.battle_bp_mod = 200
    host.battle_dp_mod = 1
    host.extra_keywords.append(Keyword.RUSH)
    host.flags.add("turn:must_block")
    engine.state.present_at_turn_start.add(host.iid)

    fillers = [
        CardInstance(card=_make_card(f"filler_{i}"), owner=p1, iid=engine.state.allocate_iid(), area=AreaType.FIELD)
        for i in range(3)
    ]
    # Full 5/5 field: observer, filler_0, host (index 2), filler_1, filler_2
    p1.field.extend([observer, fillers[0], host, fillers[1], fillers[2]])
    assert len(p1.field) == FIELD_CAP

    pc02r_watcher = CardInstance(
        card=_make_card(
            "pc02r_watcher",
            effects=[EffectSpec(EffectTiming.ON_TRANSFORM, lambda s, st, c: emitted_events.append(("PC02R_WRONG", c.source)), active_areas=(AreaType.FIELD,), official_effect="x", official_timing="変形時")],
        ),
        owner=p2,
        iid=engine.state.allocate_iid(),
        area=AreaType.FIELD,
    )
    p2.field.append(pc02r_watcher)
    assert not has_morph_trigger(pc02r_watcher)

    morphed_target = CardInstance(
        card=_make_card("host_new", color=Color.BLUE, cost={Color.BLUE: 2, Color.COLORLESS: 2}, bp=600, dp=1),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.DECK,
    )
    p1.deck.append(morphed_target)

    swapped = engine.morph_from_deck(host, morphed_target, colors=(Color.BLUE,), races=("仮面",))
    assert swapped is morphed_target
    assert len(p1.field) == FIELD_CAP
    assert p1.field == [observer, fillers[0], morphed_target, fillers[1], fillers[2]]
    assert morphed_target.rested is True
    assert morphed_target.summoning_sickness is False
    assert morphed_target.iid in engine.state.present_at_turn_start
    assert host.iid not in engine.state.present_at_turn_start
    assert morphed_target.blessings == [blessing_card]
    assert blessing_card.area is AreaType.BLESSING
    assert host.blessings == []
    # Extra modifiers and keywords from host are NOT inherited; external aura (-100) + blessing (+200) apply cleanly -> 600 + 200 - 100 = 700
    assert morphed_target.bp_mod == 0 and morphed_target.dp_mod == 0
    assert morphed_target.permanent_bp_mod == 0 and morphed_target.permanent_dp_mod == 0
    assert morphed_target.battle_bp_mod == 0 and morphed_target.battle_dp_mod == 0
    assert Keyword.RUSH not in morphed_target.extra_keywords
    assert "turn:must_block" not in morphed_target.flags
    assert engine.effective_bp(morphed_target) == 700
    assert engine.effective_dp(morphed_target) == 1
    assert emitted_events == [(EffectTiming.ON_MORPH, morphed_target)]


def test_morph_continues_battle_on_attack_trigger_and_inherits_combatant_stats() -> None:
    engine, p1, p2, pol1, _pol2 = _make_engine()
    _populate_base_mana(engine, p1, 6, color=Color.BLUE)
    p2_force = p2.forces[0]
    p2_force.life = 2

    ooo_driver = CardInstance(
        card=_make_card(
            "driver_like",
            card_type=CardType.B_MINION,
            color=Color.BLUE,
            cost={},
            bp=0,
            dp=0,
            keywords=[Keyword.KAGO],
            effects=[
                make_morph_effect_spec(
                    timing=EffectTiming.ON_ATTACK,
                    condition=lambda s, st, ctx: blessing_host(s) is ctx.source and engine.can_morph_minion(s.owner, ctx.source),
                    colors=(Color.BLUE,),
                    races=("仮面",),
                    optional=False,
                    official_effect="アタック時青仮面に変身する",
                    official_timing="アタック時",
                    active_areas=(AreaType.BLESSING,),
                    granted_by_blessing=True,
                )
            ],
        ),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.BLESSING,
    )
    weak_rider = CardInstance(
        card=_make_card("weak_rider", color=Color.BLUE, cost={Color.COLORLESS: 2}, bp=100, dp=1),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.FIELD,
        blessings=[ooo_driver],
        summoning_sickness=False,
    )
    strong_rider = CardInstance(
        card=_make_card("strong_rider", color=Color.BLUE, cost={Color.BLUE: 2, Color.COLORLESS: 3}, bp=700, dp=2, keywords=[Keyword.PENETRATE]),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.DECK,
    )
    small_blocker = CardInstance(
        card=_make_card("small_blocker", color=Color.RED, cost={Color.COLORLESS: 1}, bp=300, dp=1),
        owner=p2,
        iid=engine.state.allocate_iid(),
        area=AreaType.FIELD,
    )
    p1.field.append(weak_rider)
    p1.deck.append(strong_rider)
    p2.field.append(small_blocker)

    pol1.queue_targets([strong_rider])
    engine._policies[1].blocker_choice = small_blocker

    engine.attack(weak_rider, AttackTarget(kind=AttackTargetKind.FORCE, ref=p2_force), blocker=small_blocker)
    # Battle continued with strong_rider (700 BP vs 300 BP, Penetrate DP 2 - DP 1 = 1 damage to force_sho!)
    assert strong_rider in p1.field
    assert weak_rider in p1.deck
    assert small_blocker in p2.trash
    assert p2_force.life == 1


@pytest.mark.parametrize("pack", ["EX04", "EX04c"])
@pytest.mark.parametrize("already_morphed", [True, False])
def test_attack_blessing_shares_the_player_morph_limit(pack: str, already_morphed: bool) -> None:
    engine, owner, opponent, policy, _ = _make_engine()
    _populate_base_mana(engine, owner, 5)
    owner.movement_right_count = 1

    def instance(card: Card, area: AreaType) -> CardInstance:
        return CardInstance(card, owner, iid=engine.state.allocate_iid(), area=area, summoning_sickness=False)

    driver = instance(CARD_REGISTRY[f"blue_00_00_{pack}_00"], AreaType.BLESSING)
    attacker = instance(_make_card("attacker"), AreaType.FIELD)
    attacker.blessings.append(driver)
    other = instance(_make_card("other"), AreaType.FIELD)
    spare = instance(_make_card("spare"), AreaType.FIELD)
    owner.field.extend([attacker, other, spare])
    attack_form = instance(_make_card("attack-form"), AreaType.DECK)
    regular_form = instance(_make_card("regular-form"), AreaType.DECK)
    owner.deck.extend([attack_form, regular_form])

    if already_morphed:
        assert engine.morph_from_deck(other, regular_form) is regular_form
        assert not engine.can_morph_minion(owner, spare)
    ctx = Context(controller=owner, source=attacker, target=opponent)
    target_kind = driver.card.effects[0].resolve_target_kind(driver, engine.state, ctx)
    assert target_kind == (None if already_morphed else "deck_field_minion")
    policy.queue_targets([attack_form])
    engine.triggers.emit(EffectTiming.ON_ATTACK, ctx)
    engine.triggers.resolve_all()
    assert owner.movement_right_count == 0
    if already_morphed:
        assert attacker in owner.field and attack_form in owner.deck
        assert attacker.blessings == [driver]
    else:
        assert attack_form in owner.field and attacker in owner.deck
        assert attack_form.blessings == [driver]
        assert engine.morph_from_deck(other, regular_form) is None
    assert not engine.can_morph_minion(owner, spare)
    assert engine.ex04_morph_count_this_turn(owner) == 1


@pytest.mark.parametrize("color,blessing_id", [
    (Color.GREEN, "green_00_00_EX04_00"),
    (Color.WHITE, "white_00_00_EX04_01"),
])
def test_destroy_and_battle_win_blessings_respect_a_spent_morph(color, blessing_id) -> None:
    engine, owner, opponent, policy, _ = _make_engine()
    _populate_base_mana(engine, owner, 4, color=color)
    first = CardInstance(_make_card("first"), owner, iid=engine.state.allocate_iid(), area=AreaType.FIELD)
    form = CardInstance(_make_card("form"), owner, iid=engine.state.allocate_iid(), area=AreaType.DECK)
    owner.field.append(first)
    owner.deck.append(form)
    assert engine.morph_from_deck(first, form) is form

    blessing = CardInstance(CARD_REGISTRY[blessing_id], owner, iid=engine.state.allocate_iid(), area=AreaType.BLESSING)
    host = CardInstance(_make_card("host", color=color), owner, iid=engine.state.allocate_iid(),
                        area=AreaType.FIELD, blessings=[blessing])
    target = CardInstance(_make_card("target", color=color), owner, iid=engine.state.allocate_iid(), area=AreaType.DECK)
    owner.field.append(host)
    policy.queue_targets([target])
    if color is Color.GREEN:
        for n in range(4):
            owner.deck.append(CardInstance(_make_card(f"mill-{n}"), owner, iid=engine.state.allocate_iid(),
                                           area=AreaType.DECK))
        owner.deck.append(target)
        engine._destroy(host, source=None)
        engine.triggers.resolve_all()
        assert len(owner.trash) == 5
        assert blessing in owner.base and blessing.rested
    else:
        owner.deck.append(target)
        loser = CardInstance(_make_card("loser"), opponent, iid=engine.state.allocate_iid(), area=AreaType.TRASH)
        engine._emit_battle_win(host, loser)
    assert host in owner.field and target in owner.deck
    assert engine.ex04_morph_count_this_turn(owner) == 1


def test_player_once_per_turn_and_bike_extra_morph_with_full_base_and_turn_reset() -> None:
    engine, p1, p2, pol1, pol2 = _make_engine()
    _populate_base_mana(engine, p1, BASE_CAP, color=Color.BLUE)
    _populate_base_mana(engine, p2, 5, color=Color.BLUE)

    r1 = CardInstance(card=CARD_REGISTRY["blue_04_01_EX04_00"], owner=p1, iid=engine.state.allocate_iid(), area=AreaType.FIELD, summoning_sickness=False)
    r2 = CardInstance(card=CARD_REGISTRY["blue_04_01_EX04_00"], owner=p1, iid=engine.state.allocate_iid(), area=AreaType.FIELD, summoning_sickness=False)
    bike = CardInstance(card=CARD_REGISTRY["blue_00_00_EX04_02"], owner=p1, iid=engine.state.allocate_iid(), area=AreaType.BLESSING)
    r2.blessings.append(bike)
    r3_no_bike = CardInstance(card=CARD_REGISTRY["blue_04_01_EX04_00"], owner=p1, iid=engine.state.allocate_iid(), area=AreaType.FIELD, summoning_sickness=False)

    m1 = CardInstance(card=CARD_REGISTRY["blue_04_01_EX04_00"], owner=p1, iid=engine.state.allocate_iid(), area=AreaType.DECK)
    m2 = CardInstance(card=CARD_REGISTRY["blue_04_01_EX04_00"], owner=p1, iid=engine.state.allocate_iid(), area=AreaType.DECK)
    p1.field.extend([r1, r2, r3_no_bike])
    p1.deck.extend([m1, m2])

    # 1st Morph on P1 turn consumes once-per-turn
    assert engine.morph_from_deck(r1, m1, colors=(Color.BLUE,), races=("仮面",)) is m1
    assert not engine.can_morph_minion(p1, r3_no_bike)
    # P2 still independent!
    p2_rider = CardInstance(card=CARD_REGISTRY["blue_04_01_EX04_00"], owner=p2, iid=engine.state.allocate_iid(), area=AreaType.FIELD)
    p2_deck = CardInstance(card=CARD_REGISTRY["blue_04_01_EX04_00"], owner=p2, iid=engine.state.allocate_iid(), area=AreaType.DECK)
    p2.field.append(p2_rider)
    p2.deck.append(p2_deck)
    assert engine.can_morph_minion(p2, p2_rider)

    # Bike allows 2nd Morph on own turn and triggers full-base replacement!
    assert engine.can_morph_minion(p1, r2)
    ejected_base = p1.base[0]
    pol1.queue_targets([ejected_base])
    assert engine.morph_from_deck(r2, m2, colors=(Color.BLUE,), races=("仮面",)) is m2
    assert m2 in p1.field
    assert not m2.rested
    assert bike.area is AreaType.REMOVED
    assert bike in p1.removed
    assert len(p1.base) == BASE_CAP
    assert ejected_base not in p1.base
    assert any(ci.card.type is CardType.MANA_TOKEN and engine._mana_color_of(ci) is Color.BLUE and not ci.rested for ci in p1.base)

    # On Opponent turn, Bike does NOT allow P1 extra morph even if already morphed this turn
    # Advance to P2 turn
    p1.deck.append(CardInstance(card=CARD_REGISTRY["blue_04_01_EX04_00"], owner=p1, iid=engine.state.allocate_iid(), area=AreaType.DECK))
    for i in range(4):
        p2.deck.append(CardInstance(card=_make_card(f"p2_filler_{i}"), owner=p2, iid=engine.state.allocate_iid(), area=AreaType.DECK))
    engine.end_turn()
    engine.continue_standby()
    assert engine.state.active is p2
    assert engine.can_morph_minion(p1, m1)  # Reset because new turn started!
    bike_opp_turn = CardInstance(card=CARD_REGISTRY["blue_00_00_EX04_02"], owner=p1, iid=engine.state.allocate_iid(), area=AreaType.BLESSING)
    m2.blessings.append(bike_opp_turn)
    # P1 morphs once during P2's turn -> next extra check is False on P2 turn
    assert engine.morph_from_deck(m1, colors=(Color.BLUE,), races=("仮面",)) is not None
    assert not engine.can_morph_minion(p1, m2)


def _submit_choose(match: AuthoritativeMatch, player_id: str, action_id: str, prompt: dict[str, Any], option_id: str) -> None:
    result = match.submit_action(
        SubmittedAction(
            match_id=match.match_id,
            player_id=player_id,
            client_action_id=action_id,
            expected_revision=match.revision,
            action={
                "kind": CHOOSE_PROMPT_OPTION,
                "promptId": prompt["id"],
                "optionId": option_id,
                "payload": {},
            },
        )
    )
    assert result.accepted, result.rejection


def test_automatic_lethal_attack_cannot_swap_the_rider_before_game_over() -> None:
    engine, owner, opponent, policy, _ = _make_engine()
    _populate_base_mana(engine, owner, 5, color=Color.BLUE)
    card = CARD_REGISTRY["blue_04_01_EX04c_00"]
    rider = CardInstance(card, owner, iid=engine.state.allocate_iid(), area=AreaType.FIELD, summoning_sickness=False)
    form = CardInstance(card, owner, iid=engine.state.allocate_iid(), area=AreaType.DECK)
    owner.field.append(rider)
    owner.deck.append(form)
    engine.state.present_at_turn_start.add(rider.iid)
    policy.queue_targets([form])
    owner.life = 4
    opponent.life = 1

    with pytest.raises(GameOver) as result:
        engine.attack(rider, AttackTarget(kind=AttackTargetKind.PLAYER, ref=opponent))
    assert result.value.winner is owner
    assert opponent.life == 0
    assert rider in owner.field and form in owner.deck
    assert engine.ex04_morph_count_this_turn(owner) == 0


def _sagozo_attack(*, remaining_life: int | None = None) -> tuple[AuthoritativeMatch, CardInstance]:
    match = AuthoritativeMatch(InitialMatchSpec.standard(match_id="ex04-morph-privacy", seed=40499))
    session = match.session
    engine = session.engine
    p1, p2 = engine.state.players

    # Clear initial opening hands/fields safely and set Turn 2 Main Phase
    for pl in (p1, p2):
        pl.hand.clear()
        pl.field.clear()
        pl.base.clear()
        pl.deck.clear()
    _populate_base_mana(engine, p1, 5, color=Color.BLUE)
    p2.forces = [ForceInstance(force=ALL_FORCES["force_sho"], owner=p2, life=2, rested=True)]
    sagozo = CardInstance(card=CARD_REGISTRY["blue_04_01_EX04_00"], owner=p1, iid=engine.state.allocate_iid(), area=AreaType.FIELD, summoning_sickness=False)
    secret_candidate = CardInstance(card=CARD_REGISTRY["blue_04_01_EX04_00"], owner=p1, iid=engine.state.allocate_iid(), area=AreaType.DECK)
    secret_other_deck = CardInstance(card=_make_card("secret_vanilla_deck_card", name_jp="秘密のデッキ札"), owner=p1, iid=engine.state.allocate_iid(), area=AreaType.DECK)
    p1.field.append(sagozo)
    p1.deck.extend([secret_candidate, secret_other_deck])
    if remaining_life is not None:
        engine.state.present_at_turn_start.add(sagozo.iid)
        p2.life = engine.effective_dp(sagozo) + remaining_life

    engine.state.turn = 2
    engine.state.active_idx = 0
    engine.state.phase = Phase.MAIN
    engine.state.step = Step.MAIN
    session._pending_mulligans.clear()
    session._prompt_main_action()

    # Drive the attack through both players' actual Flash choices.
    p1_view = match.get_view_for("player_1")
    atk_opt = next(o for o in p1_view["prompt"]["options"] if o.get("kind") == "attack")
    _submit_choose(match, "player_1", "a1", p1_view["prompt"], atk_opt["id"])
    p1_view = match.get_view_for("player_1")
    target_kind = "force" if remaining_life is None else "player"
    tgt_opt = next(o for o in p1_view["prompt"]["options"] if o.get("kind") == target_kind)
    _submit_choose(match, "player_1", "a2", p1_view["prompt"], tgt_opt["id"])

    p2_view = match.get_view_for("player_2")
    p2_pass = next(o for o in p2_view["prompt"]["options"] if o.get("kind") == "flash_pass")
    _submit_choose(match, "player_2", "a3", p2_view["prompt"], p2_pass["id"])

    p1_view = match.get_view_for("player_1")
    p1_pass = next(o for o in p1_view["prompt"]["options"] if o.get("kind") == "flash_pass")
    _submit_choose(match, "player_1", "a4", p1_view["prompt"], p1_pass["id"])
    return match, secret_candidate


@pytest.mark.parametrize("remaining_life", [0, 1])
def test_player_lethal_ends_match_before_damage_morph(remaining_life: int) -> None:
    match, candidate = _sagozo_attack(remaining_life=remaining_life)
    session = match.session
    p1, p2 = session.engine.state.players
    assert p2.life == remaining_life
    assert candidate in p1.deck
    assert session.engine.ex04_morph_count_this_turn(p1) == 0
    if remaining_life:
        assert session.prompt["kind"] == "effect_target"
        assert any(o.get("cardIid") == candidate.iid for o in session.prompt["options"])
        return
    assert session.prompt["kind"] == "game_over"
    assert session._game_over["winner"] == p1.name
    events = match.get_view_for("player_1")["animationEvents"]
    damage = next(i for i, event in enumerate(events) if event["type"] == "damage")
    assert [e["type"] for e in events[damage:]] == ["damage", "game_result"]


def test_morph_private_visibility_no_hidden_deck_leak_in_authoritative_match() -> None:
    match, secret_candidate = _sagozo_attack()
    engine = match.session.engine
    p1 = engine.state.players[0]

    # Morph prompt is now active ONLY for P1
    p1_view = match.get_view_for("player_1")
    p2_view = match.get_view_for("player_2")
    assert p1_view["prompt"]["kind"] == "effect_target"
    assert any(o.get("cardIid") == secret_candidate.iid for o in p1_view["prompt"]["options"])
    assert p2_view["prompt"] is None
    dumped_p2 = json.dumps(p2_view, ensure_ascii=False)
    assert "secret_vanilla_deck_card" not in dumped_p2
    assert secret_candidate.iid not in [c.get("iid") for c in p2_view["players"]["opponent"]["field"]]

    choose_morph = next(o for o in p1_view["prompt"]["options"] if o.get("cardIid") == secret_candidate.iid)
    _submit_choose(match, "player_1", "a5", p1_view["prompt"], choose_morph["id"])

    assert engine.ex04_morph_count_this_turn(p1) == 1
    assert not engine.can_morph_minion(p1, secret_candidate)
    p2_after = match.get_view_for("player_2")
    assert "secret_vanilla_deck_card" not in json.dumps(p2_after, ensure_ascii=False)
    assert any(c.get("iid") == secret_candidate.iid for c in p2_after["players"]["opponent"]["field"])


def test_shared_mechanics_magic_protection_force_rest_standby_lock_movement_lock_and_graceful_exit() -> None:
    engine, p1, p2, pol1, _pol2 = _make_engine()
    _populate_base_mana(engine, p1, 4, color=Color.WHITE)

    # 1. Magic-only selection ward + Force-unblockable Bless
    ward_bless = CardInstance(
        card=_make_card(
            "ward_bless",
            card_type=CardType.B_MINION,
            color=Color.WHITE,
            cost={},
            bp=200,
            dp=0,
            keywords=[Keyword.KAGO],
            effects=[
                EffectSpec(
                    EffectTiming.CONTINUOUS,
                    lambda _s, _st, _ctx: None,
                    active_areas=(AreaType.BLESSING,),
                    params={"granted_by_blessing": True, "protect_from_opponent_magic_select": True},
                    official_effect="相手マジック選択不可",
                    official_timing="常時",
                ),
                EffectSpec(
                    EffectTiming.CONTINUOUS,
                    lambda _s, _st, _ctx: None,
                    active_areas=(AreaType.BLESSING,),
                    params={"granted_by_blessing": True, "unblockable_when_attacking_force": True},
                    official_effect="フォース攻撃時ブロックされない",
                    official_timing="自分のターン",
                ),
            ],
        ),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.BLESSING,
    )
    warded = CardInstance(card=_make_card("warded", color=Color.WHITE, bp=500), owner=p1, iid=engine.state.allocate_iid(), area=AreaType.FIELD, blessings=[ward_bless])
    p1.field.append(warded)
    opp_magic = CardInstance(card=_make_card("opp_magic", card_type=CardType.MAGIC, color=Color.PURPLE), owner=p2, iid=engine.state.allocate_iid(), area=AreaType.HAND)
    opp_minion = CardInstance(card=_make_card("opp_minion", color=Color.PURPLE), owner=p2, iid=engine.state.allocate_iid(), area=AreaType.FIELD)
    p2.hand.append(opp_magic)
    p2.field.append(opp_minion)

    assert not engine._can_effect_select(opp_magic, warded)
    assert engine._can_effect_select(opp_minion, warded)
    assert engine._can_effect_select(CardInstance(card=_make_card("own_magic", card_type=CardType.MAGIC), owner=p1, iid=999), warded)

    # Unblockable when attacking Force vs allowed when attacking Player
    engine._flash_ctx = ("attack", warded, AttackTarget(kind=AttackTargetKind.FORCE, ref=p2.forces[0]))
    assert engine.legal_blockers(warded) == []
    engine._flash_ctx = ("attack", warded, AttackTarget(kind=AttackTargetKind.PLAYER, ref=p2))
    assert engine.legal_blockers(warded) == [opp_minion]
    engine._flash_ctx = None

    # 2. ON_FORCE_RESTED vs ON_REST + until_player Standby lock
    force_rest_count: list[int] = []
    minion_rest_cards: list[CardInstance] = []
    gold_obs = CardInstance(
        card=_make_card(
            "gold_obs",
            color=Color.GREEN,
            effects=[
                EffectSpec(
                    EffectTiming.ON_REST,
                    lambda s, st, c: minion_rest_cards.extend(c.target),
                    condition=lambda s, st, c: s.area is AreaType.FIELD,
                    active_areas=(AreaType.FIELD,),
                    official_effect="m_rest",
                    official_timing="常時",
                ),
                EffectSpec(
                    EffectTiming.ON_FORCE_RESTED,
                    lambda s, st, c: force_rest_count.append(len(c.target)),
                    condition=lambda s, st, c: s.area is AreaType.FIELD,
                    active_areas=(AreaType.FIELD,),
                    official_effect="f_rest",
                    official_timing="常時",
                ),
            ],
        ),
        owner=p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.FIELD,
    )
    p1.field.append(gold_obs)
    p2_force = p2.forces[0]
    p2_force.rested = False
    engine.rest_target(p2_force)
    engine.prevent_activation_until_next_standby_end(p2_force, until_player=p1)
    assert force_rest_count == [1]
    assert minion_rest_cards == []
    assert not engine.refresh_target(p2_force)

    # Next-opponent-turn movement lock
    for i in range(4):
        p1.deck.append(CardInstance(card=_make_card(f"p1_sfill_{i}"), owner=p1, iid=engine.state.allocate_iid(), area=AreaType.DECK))
        p2.deck.append(CardInstance(card=_make_card(f"p2_sfill_{i}"), owner=p2, iid=engine.state.allocate_iid(), area=AreaType.DECK))
    engine.lock_next_opponent_turn_movement(p2)
    engine.end_turn()
    engine.continue_standby()  # P2 turn starts
    assert engine.state.active is p2
    assert engine._movement_locked(opp_minion)
    # p2_force stayed locked until P1's next Standby!
    assert p2_force.rested is True
    assert not engine.refresh_target(p2_force)

    # Advance to P1 turn -> p2_force unlocks after P1 Standby!
    engine.end_turn()
    engine.continue_standby()
    assert engine.state.active is p1
    assert engine.refresh_target(p2_force) is True

    # 3. Graceful return without RuntimeError when blessing leaves host mid-resolution
    assert blessing_host(ward_bless) is warded
    ward_bless.area = AreaType.TRASH
    warded.blessings.clear()
    assert blessing_host(ward_bless) is None


def test_trash_return_non_stacking_and_timing_filter_separation() -> None:
    engine, p1, _p2, _pol1, _pol2 = _make_engine()
    magic1 = _make_card("m1", name_jp="ロストブレイズ", card_type=CardType.MAGIC, color=Color.BLUE)
    register_trash_return_on_morph(magic1, official_effect="自分のミニオンが変身するたび、このカードを手札に戻す。この効果は重複しない。")
    ci1 = CardInstance(card=magic1, owner=p1, iid=engine.state.allocate_iid(), area=AreaType.TRASH)
    ci2 = CardInstance(card=magic1, owner=p1, iid=engine.state.allocate_iid(), area=AreaType.TRASH)
    p1.trash.extend([ci1, ci2])

    host = CardInstance(card=CARD_REGISTRY["blue_04_01_EX04_00"], owner=p1, iid=engine.state.allocate_iid(), area=AreaType.FIELD)
    deck_r = CardInstance(card=CARD_REGISTRY["blue_04_01_EX04_00"], owner=p1, iid=engine.state.allocate_iid(), area=AreaType.DECK)
    _populate_base_mana(engine, p1, 4, color=Color.BLUE)
    p1.field.append(host)
    p1.deck.append(deck_r)

    assert engine.morph_from_deck(host, deck_r, colors=(Color.BLUE,), races=("仮面",)) is deck_r
    assert len(p1.hand) == 1 and p1.hand[0] in (ci1, ci2)
    assert len(p1.trash) == 1

    # Timing filter distinguishes ON_SUMMON / ON_MORPH vs ON_TRANSFORM
    summon_card = CardInstance(card=_make_card("sum", triggers=[Trigger(TriggerTiming.ON_PLAY, lambda s, st, c: None)]), owner=p1, iid=1)
    morph_card = CardInstance(card=CARD_REGISTRY["blue_04_01_EX04_00"], owner=p1, iid=2)
    pc02r_card = CardInstance(card=_make_card("trf", effects=[EffectSpec(EffectTiming.ON_TRANSFORM, lambda s, st, c: None, official_effect="t", official_timing="変形時")]), owner=p1, iid=3)
    assert has_summon_or_morph_trigger(summon_card)
    assert has_summon_or_morph_trigger(morph_card)
    assert not has_summon_or_morph_trigger(pc02r_card)

    matcher = effect_target_filter(
        engine,
        EffectSpec(EffectTiming.ON_DESTROY, lambda *_: None, params={"has_any_timing": (EffectTiming.ON_SUMMON, EffectTiming.ON_MORPH)}),
        source=host,
    )
    assert matcher(summon_card)
    assert matcher(morph_card)
    assert not matcher(pc02r_card)
    assert has_all_races(morph_card, "仮面")
    cloned = clone_effect_for_copied_morph(morph_card.card.effects[-1])
    assert cloned.timing is EffectTiming.ON_MORPH
