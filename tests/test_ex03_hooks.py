from __future__ import annotations

import zz.decks  # noqa: F401 - ensures CARD_REGISTRY includes EX:03 cards
from zz.cards import CARD_REGISTRY
from zz.effects import EffectSpec, EffectTiming, effect_target_filter
from zz.engine import IllegalActionError
from zz.enums import AreaType, AttackTargetKind, CardType, Color, Keyword, Step, TriggerTiming
from zz.ex03_cards.green_06_01_EX03_00 import _refresh_self_on_flying_summon
from zz.ex03_cards.yellow_07_01_EX03_02 import (
    _grant_battle_double_magic,
    _heal_owner_on_dp_damage,
)
from zz.ex03_helpers import (
    BRAVE_RACE,
    BS_RACE,
    CARD_BATTLER_RACE,
    CORE_ID,
    GIANT_RACE,
    GOLEM_RACE,
    ZODIAC_DEITY_RACE,
    activate_matching_own_minions,
    all_mana_rested,
    attach_core_to_unblessed_bs_minion,
    base_mana_color_count,
    bless_bs_min_cost,
    configure_brave_card,
    convert_colorless_mana_to_chosen_color,
    convert_colorless_mana_to_core,
    destroyed_group,
    discard_all_hand_and_draw_to_opponent,
    distinct_colored_mana_count,
    has_any_blessing,
    has_brave_blessing,
    has_core_blessing,
    has_race,
    is_representative_destroy,
    look_top_n_add_all_matching,
    look_top_n_pick_to_hand,
    look_top_one_add_if_matches,
    mill_opponent_top,
    mill_own_top,
    opponent_magic_untargetable,
    optional_rest_own_force,
    place_card_battler_base_minion_from_hand,
    place_cores_to_base,
    register_cost_reduction,
    return_trash_magic_to_hand,
    summon_matching_from_trash,
)
from zz.forces import F_CHIRON, F_CYCLOPS
from zz.model import Action, AttackTarget, Card, CardInstance, Context, ForceInstance, Player, Trigger
from zz.web.debug_tools import setup_debug_fixed_board, setup_debug_lab
from zz.web.session import GameSession


def _new_session(seed: int = 4100, *, card_id: str = "blue_07_01_EX03_00", zone: str = "hand") -> tuple[GameSession, Player, Player]:
    session = GameSession(seed=seed, mode="god")
    setup_debug_lab(
        session,
        card_id,
        zone=zone,
        player_forces=("force_sho", "force_chi"),
        opponent_forces=("force_sho", "force_chi"),
        compact_board=True,
        non_minion_mana_only=True,
    )
    setup_debug_fixed_board(
        session,
        active_side="P1",
        control_both=True,
        preserve_board=True,
        step="main",
    )
    p1, p2 = session.engine.state.players
    p1.hand.clear()
    p1.trash.clear()
    p1.field.clear()
    p1.base.clear()
    p2.field.clear()
    p2.base.clear()
    p2.trash.clear()
    p1.movement_right_count = 1
    session.prompt = None
    return session, p1, p2


class _FirstTargetPolicy:
    def choose_target(self, _engine, _kind, min_n, max_n, eligible):
        if not eligible or max_n <= 0:
            return []
        take = max(min_n, 1)
        return list(eligible[: min(max_n, take)])


def _put(engine, owner: Player, area: AreaType, card: Card, *, rested: bool = False) -> CardInstance:
    ci = CardInstance(card, owner, iid=engine.state.allocate_iid(), area=area, rested=rested)
    getattr(owner, area.value).append(ci)
    return ci


def test_polished_ex03_cards_return_silently_outside_field():
    session, p1, _p2 = _new_session(4101)
    engine = session.engine
    hercules = _put(engine, p1, AreaType.TRASH, CARD_REGISTRY["green_06_01_EX03_00"], rested=True)
    isfiel = _put(engine, p1, AreaType.HAND, CARD_REGISTRY["yellow_07_01_EX03_02"])
    p1.life = 4

    _refresh_self_on_flying_summon(hercules, engine.state, Context(controller=p1, source=hercules))
    _heal_owner_on_dp_damage(isfiel, engine.state, Context(controller=p1, source=isfiel))
    _grant_battle_double_magic(isfiel, engine.state, Context(controller=p1, source=isfiel))

    assert hercules.rested is True
    assert p1.life == 4
    assert engine.BATTLE_DOUBLE_MAGIC_FLAG not in p1.flags


def test_matched_effect_segment_distinguishes_multiple_attack_clauses():
    session, p1, _p2 = _new_session(4102)
    gundinos = CardInstance(CARD_REGISTRY["red_08_01_EX03_00"], p1, iid=session.engine.state.allocate_iid())
    eff0, eff1 = gundinos.card.effects
    fields0 = session._effect_text_fields(gundinos, eff0)
    fields1 = session._effect_text_fields(gundinos, eff1)

    assert "BP400" in fields0["effectTextJp"]
    assert "400BP" in fields0["effectTextEn"]
    assert "400" in fields0["effectTextZh"]
    assert "フォース1つ" in fields1["effectTextJp"]
    assert "Forces" in fields1["effectTextEn"]
    assert "Force" in fields1["effectTextZh"]


def test_on_blocked_trigger_fires_with_attacker_and_blocker_context():
    session, p1, p2 = _new_session(4103)
    engine = session.engine
    events: list[tuple[CardInstance, CardInstance, CardInstance]] = []

    attacker_card = Card(
        id="test_on_blocked_attacker",
        name_jp="Blocked Attacker",
        name_en="Blocked Attacker",
        type=CardType.F_MINION,
        cost={Color.GREEN: 1},
        bp=600,
        dp=1,
        effects=[
            EffectSpec(
                EffectTiming.ON_BLOCKED,
                lambda source, state, ctx: events.append((source, ctx.source, ctx.target)),
                condition=lambda source, state, ctx: (
                    source.area is AreaType.FIELD and state.active is source.owner and ctx.source is source
                ),
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            )
        ],
    )
    watcher_card = Card(
        id="test_on_blocked_watcher",
        name_jp="Blocked Watcher",
        name_en="Blocked Watcher",
        type=CardType.F_MINION,
        cost={Color.BLUE: 1},
        printed_color=Color.BLUE,
        bp=300,
        dp=1,
        effects=[
            EffectSpec(
                EffectTiming.ON_BLOCKED,
                lambda source, state, ctx: events.append((source, ctx.source, ctx.target)),
                condition=lambda source, state, ctx: (
                    source.area is AreaType.FIELD
                    and state.active is source.owner
                    and isinstance(ctx.source, CardInstance)
                    and ctx.source.owner is source.owner
                ),
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            )
        ],
    )
    atk = _put(engine, p1, AreaType.FIELD, attacker_card)
    watcher = _put(engine, p1, AreaType.FIELD, watcher_card)
    blk = _put(
        engine,
        p2,
        AreaType.FIELD,
        Card("blk", "Blocker", "Blocker", CardType.F_MINION, bp=200, dp=1),
    )

    chosen = engine.declare_block(atk, AttackTarget(AttackTargetKind.PLAYER, p2), blk)
    assert chosen is blk
    assert events == [(atk, atk, blk), (watcher, atk, blk)]


def test_retreat_enters_rested_and_cannot_move_on_own_turn():
    session, p1, p2 = _new_session(4104)
    engine = session.engine

    retreat_rested_card = Card(
        id="test_retreat_rested",
        name_jp="Retreat Rested",
        name_en="Retreat Rested",
        type=CardType.F_MINION,
        cost={Color.YELLOW: 1},
        bp=200,
        dp=0,
        retreat_enters_rested=True,
    )
    for force in p2.forces:
        force.destroyed = True
    minion1 = _put(engine, p1, AreaType.FIELD, retreat_rested_card)
    engine.move_card(minion1, "field_to_base")
    assert minion1 in p1.base
    assert minion1.rested is True

    minion2 = _put(engine, p1, AreaType.FIELD, retreat_rested_card)
    engine.move_target_to_base(minion2, rested=False, source=None)
    assert minion2 in p1.base
    assert minion2.rested is True

    locked_card = Card(
        id="test_own_turn_locked",
        name_jp="Own Turn Locked",
        name_en="Own Turn Locked",
        type=CardType.F_MINION,
        cost={},
        bp=200,
        dp=0,
        cannot_move_on_own_turn=True,
    )
    locked = _put(engine, p1, AreaType.FIELD, locked_card)
    assert engine._movement_locked(locked) is True
    assert any(eff.get("kind") == "cannot_move" for eff in engine.card_active_effects(locked))
    p1.movement_right_count = 1
    try:
        engine.move_card(locked, "field_to_base")
        raise AssertionError("expected IllegalActionError moving own-turn locked minion")
    except IllegalActionError:
        pass

    engine.state.active_idx = 1
    assert engine._movement_locked(locked) is False
    engine.move_target_to_base(locked, rested=True, source=None)
    assert locked in p1.base
    engine.state.active_idx = 0
    assert locked.area is not AreaType.FIELD
    assert not any(eff.get("kind") == "cannot_move" for eff in engine.card_active_effects(locked))
    assert engine.can_move_base_minion_to_field(p1, locked) is True


def test_suppress_summon_effects_max_cost_keeps_cooperation_and_continuous_listeners():
    session, p1, p2 = _new_session(4105)
    engine = session.engine
    log: list[str] = []

    suppressor = Card(
        id="test_suppressor",
        name_jp="Suppressor",
        name_en="Suppressor",
        type=CardType.F_MINION,
        cost={Color.BLUE: 1, Color.COLORLESS: 1},
        bp=200,
        dp=1,
        keywords=[Keyword.COOPERATION],
        effects=[
            EffectSpec(
                EffectTiming.ON_SUMMON,
                lambda s, st, ctx: log.append("suppressor_coop"),
                condition=lambda s, st, ctx: ctx.source is s and s.area is AreaType.FIELD,
                official_timing="召喚時",
                official_condition="連携：「カードバトラー」",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.CONTINUOUS,
                lambda s, st, ctx: None,
                params={"suppress_summon_effects_max_cost": 2},
                official_timing="常時",
                active_areas=(AreaType.FIELD,),
            ),
        ],
    )
    cost2_summoner = Card(
        id="test_cost2_summoner",
        name_jp="Cost2 Summoner",
        name_en="Cost2 Summoner",
        type=CardType.F_MINION,
        cost={Color.BLUE: 1, Color.COLORLESS: 1},
        bp=200,
        dp=1,
        effects=[
            EffectSpec(
                EffectTiming.ON_SUMMON,
                lambda s, st, ctx: log.append("cost2_summon_should_not_run"),
                condition=lambda s, st, ctx: ctx.source is s and s.area is AreaType.FIELD,
                official_timing="召喚時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_SUMMON,
                lambda s, st, ctx: log.append("cost2_unlabeled_summon_suppressed"),
                condition=lambda s, st, ctx: ctx.source is s and s.area is AreaType.FIELD,
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_SUMMON,
                lambda s, st, ctx: log.append(f"listener_saw_{ctx.source.card.id}"),
                condition=lambda s, st, ctx: s.area is AreaType.FIELD and ctx.source is not s,
                official_timing="常時",
                active_areas=(AreaType.FIELD,),
            ),
        ],
    )
    cost3_summoner = Card(
        id="test_cost3_summoner",
        name_jp="Cost3 Summoner",
        name_en="Cost3 Summoner",
        type=CardType.F_MINION,
        cost={Color.BLUE: 1, Color.COLORLESS: 2},
        bp=300,
        dp=1,
        effects=[
            EffectSpec(
                EffectTiming.ON_SUMMON,
                lambda s, st, ctx: log.append("cost3_summon_ok"),
                condition=lambda s, st, ctx: ctx.source is s and s.area is AreaType.FIELD,
                official_timing="召喚時",
                active_areas=(AreaType.FIELD,),
            )
        ],
    )

    sup_hand = _put(engine, p1, AreaType.HAND, suppressor)
    for _ in range(2):
        _put(engine, p1, AreaType.BASE, CardInstance(CARD_REGISTRY["blue_00_01_00_00"], p1).card)
    engine.play_card(sup_hand)
    assert log == ["suppressor_coop"]

    c2_opp = _put(engine, p2, AreaType.FIELD, cost2_summoner)
    engine._emit_summon(p2, c2_opp)
    engine.triggers.resolve_all()
    assert "cost2_summon_should_not_run" not in log
    assert "cost2_unlabeled_summon_suppressed" not in log

    c3_hand = _put(engine, p1, AreaType.HAND, cost3_summoner)
    for _ in range(3):
        _put(engine, p1, AreaType.BASE, CardInstance(CARD_REGISTRY["blue_00_01_00_00"], p1).card)
    engine.play_card(c3_hand)
    assert "cost3_summon_ok" in log
    assert "listener_saw_test_cost3_summoner" in log


def test_rested_forces_keep_abilities_active_and_card_used_observer():
    session, p1, p2 = _new_session(4106)
    engine = session.engine

    p1.forces = [ForceInstance(F_CYCLOPS, p1, life=2, rested=True), ForceInstance(F_CHIRON, p1, life=4, rested=True)]
    engine.install_forces(p1, p1.forces)
    refreshes: list[CardInstance] = []

    keeper_card = Card(
        id="test_force_keeper",
        name_jp="Keeper",
        name_en="Keeper",
        type=CardType.F_MINION,
        cost={Color.BLUE: 1},
        bp=300,
        dp=1,
        effects=[
            EffectSpec(
                EffectTiming.CONTINUOUS,
                lambda s, st, ctx: None,
                params={"keep_rested_forces_active": True},
                official_timing="常時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_CARD_USED,
                lambda s, st, ctx: refreshes.append(s) or st.engine.refresh_target(s),
                condition=lambda s, st, ctx: (
                    s.area is AreaType.FIELD
                    and isinstance(ctx.source, CardInstance)
                    and ctx.source.card.type is CardType.MAGIC
                ),
                official_timing="常時",
                active_areas=(AreaType.FIELD,),
            ),
        ],
    )
    keeper = _put(engine, p1, AreaType.FIELD, keeper_card, rested=True)
    magic = _put(engine, p1, AreaType.HAND, CARD_REGISTRY["yellow_02_03_00_00"])
    magic_opp = _put(
        engine,
        p2,
        AreaType.HAND,
        Card("opp_m", "OppM", "OppM", CardType.MAGIC, cost={Color.YELLOW: 1}, effects=[]),
    )

    # F_CYCLOPS is rested, yet keeper grants BP+100 and F_CHIRON reduces Magic free cost by 2.
    assert engine.effective_bp(keeper) == 400
    assert sum(engine.effective_cost(p1, magic).values()) <= sum(magic.card.cost.values())

    p2.hand.remove(magic_opp)
    engine._begin_magic_cast(magic_opp, Context(controller=p2, source=magic_opp))
    frame = engine._magic_cast_frames[magic_opp.iid]
    frame.dispatching = False
    engine._finish_magic_cast_if_ready(frame)
    engine.triggers.resolve_all()

    assert keeper in refreshes
    assert keeper.rested is False

    p1.field.remove(keeper)
    keeper.area = AreaType.TRASH
    assert engine.effective_bp(keeper) == 300


def test_non_stacking_key_deduplicates_per_event_not_across_events():
    session, p1, p2 = _new_session(4107)
    engine = session.engine
    fired_on: list[tuple[int, int]] = []

    non_stacker = Card(
        id="test_non_stacker",
        name_jp="NonStacker",
        name_en="NonStacker",
        type=CardType.F_MINION,
        cost={Color.BLUE: 1},
        bp=500,
        dp=1,
        effects=[
            EffectSpec(
                EffectTiming.ON_DESTROY,
                lambda s, st, ctx: fired_on.append((s.iid, ctx.target.iid)),
                condition=lambda s, st, ctx: (
                    s.area is AreaType.FIELD
                    and isinstance(ctx.target, CardInstance)
                    and ctx.target.owner is not s.owner
                ),
                params={"non_stacking_key": "ex03_test_destroy_mill"},
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_BLESS,
                lambda s, st, ctx: st.engine.grant_movement_right(s.owner, 1),
                condition=lambda s, st, ctx: s.area is AreaType.FIELD and st.active is s.owner,
                params={"non_stacking_key": "ex03_test_bless_move"},
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
        ],
    )
    copy_a = _put(engine, p1, AreaType.FIELD, non_stacker)
    copy_b = _put(engine, p1, AreaType.FIELD, non_stacker)
    victim1 = _put(engine, p2, AreaType.FIELD, Card("v1", "V1", "V1", CardType.F_MINION, bp=100))
    victim2 = _put(engine, p2, AreaType.FIELD, Card("v2", "V2", "V2", CardType.F_MINION, bp=100))

    engine._enter_effect_resolution()
    try:
        engine.destroy_target(victim1, copy_a)
        engine.destroy_target(victim2, copy_a)
    finally:
        engine._leave_effect_resolution()
    engine.triggers.resolve_all()
    assert len(fired_on) == 2
    assert {target_iid for _, target_iid in fired_on} == {victim1.iid, victim2.iid}

    p1.movement_right_count = 3
    bs_host = _put(engine, p1, AreaType.FIELD, Card("h", "H", "H", CardType.F_MINION, cost={Color.GREEN: 3}, race_jp=BS_RACE, bp=400))
    m1 = _put(engine, p1, AreaType.BASE, CARD_REGISTRY["colorless_00_00_04_03"])
    m2 = _put(engine, p1, AreaType.BASE, CARD_REGISTRY["colorless_00_00_04_03"])
    bs_host.card.max_blessings = 2

    before_move = p1.movement_right_count
    engine.bless(m1, bs_host)  # consumes 1, non-stacking grants +1 once across copy_a & copy_b -> net 0
    assert p1.movement_right_count == before_move
    engine.bless(m2, bs_host)  # second distinct bless event grants +1 once again -> net 0
    assert p1.movement_right_count == before_move


def test_battle_hand_card_min_cost_restriction_and_battle_cleanup():
    session, p1, p2 = _new_session(4108)
    engine = session.engine

    magic_cost5 = _put(engine, p2, AreaType.HAND, CARD_REGISTRY["red_05_03_01_00"])
    magic_cost2 = _put(engine, p2, AreaType.HAND, CARD_REGISTRY["yellow_02_03_00_00"])
    flying_cost6 = _put(engine, p2, AreaType.HAND, CARD_REGISTRY["green_06_01_EX03_00"])
    # Reduce flying_cost6's effective cost in hand via green minions on P2 field:
    for _ in range(4):
        _put(engine, p2, AreaType.FIELD, Card("g", "G", "G", CardType.F_MINION, printed_color=Color.GREEN, bp=100))

    assert engine.effective_cost(p2, flying_cost6).get(Color.COLORLESS, 0) == 0

    engine.restrict_battle_hand_card_min_cost(p2, 5)
    assert engine.can_use_card(p2, magic_cost5) is False
    assert engine.can_use_card(p2, flying_cost6) is False
    assert engine.can_use_card(p2, magic_cost2) is True
    assert any(
        eff.get("kind") == "battle_hand_card_min_cost_locked" and eff.get("minOriginalCost") == 5
        for eff in engine.player_active_effects(p2)
    )

    engine._clear_battle_effects()
    assert engine.can_use_card(p2, magic_cost5) is True
    assert engine.can_use_card(p2, flying_cost6) is True
    assert not any(
        eff.get("kind") == "battle_hand_card_min_cost_locked"
        for eff in engine.player_active_effects(p2)
    )


def test_untargetable_by_opponent_magic_and_lock_opponent_minion_refresh():
    session, p1, p2 = _new_session(4109)
    engine = session.engine

    god_card = Card(
        id="test_god_sechs",
        name_jp="God Sechs",
        name_en="God Sechs",
        type=CardType.F_MINION,
        cost={Color.COLORLESS: 5},
        bp=1100,
        dp=3,
        effect_targetable=opponent_magic_untargetable,
        effects=[
            EffectSpec(
                EffectTiming.CONTINUOUS,
                lambda s, st, ctx: None,
                condition=lambda s, st, ctx: distinct_colored_mana_count(s.owner, st) >= 3,
                params={"lock_opponent_minion_refresh": True},
                official_timing="常時",
                active_areas=(AreaType.FIELD,),
            )
        ],
    )
    god = _put(engine, p1, AreaType.FIELD, god_card)
    own_magic = _put(engine, p1, AreaType.HAND, CARD_REGISTRY["yellow_02_03_00_00"])
    opp_magic = _put(engine, p2, AreaType.HAND, CARD_REGISTRY["yellow_02_03_00_00"])
    opp_minion_src = _put(engine, p2, AreaType.FIELD, Card("m", "M", "M", CardType.F_MINION, bp=300))

    assert engine._can_effect_select(opp_magic, god) is False
    assert engine._can_effect_select(own_magic, god) is True
    assert engine._can_effect_select(opp_minion_src, god) is True

    _put(engine, p1, AreaType.BASE, CardInstance(CARD_REGISTRY["red_00_01_00_00"], p1).card)
    _put(engine, p1, AreaType.BASE, CardInstance(CARD_REGISTRY["yellow_00_01_00_00"], p1).card)
    assert engine.refresh_target(opp_minion_src) is False  # not rested yet
    opp_minion_src.rested = True
    assert engine.refresh_target(opp_minion_src) is True  # only 2 colors in Base

    opp_minion_src.rested = True
    purple_mana = _put(engine, p1, AreaType.BASE, CardInstance(CARD_REGISTRY["purple_00_00_04_02"], p1).card)
    assert distinct_colored_mana_count(p1, engine.state) == 3
    assert engine._minion_activation_locked(opp_minion_src) is True
    aura = next(eff for eff in engine.card_active_effects(opp_minion_src) if eff.get("kind") == "cannot_activate_aura")
    assert aura["sourceType"] == "card" and aura["sourceCardId"] == god.card.id
    assert engine.refresh_target(opp_minion_src) is False
    assert opp_minion_src.rested is True

    engine._refresh_rest_state(p2, opp_minion_src)
    assert opp_minion_src.rested is True

    p1.base.remove(purple_mana)
    assert engine.refresh_target(opp_minion_src) is True
    assert opp_minion_src.rested is False


def test_rested_brave_kago_can_bless_on_own_turn_only():
    session, p1, _p2 = _new_session(4110)
    engine = session.engine

    zeusis = Card(
        id="test_zeusis",
        name_jp="Zeusis",
        name_en="Zeusis",
        type=CardType.F_MINION,
        cost={Color.GREEN: 2, Color.COLORLESS: 2},
        bp=500,
        dp=1,
        effects=[
            EffectSpec(
                EffectTiming.CONTINUOUS,
                lambda s, st, ctx: None,
                condition=lambda s, st, ctx: s.area is AreaType.FIELD and st.active is s.owner,
                params={"allow_rested_bless": True, "allow_rested_bless_race": BRAVE_RACE},
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            )
        ],
    )
    _put(engine, p1, AreaType.FIELD, zeusis)
    host = _put(
        engine,
        p1,
        AreaType.FIELD,
        Card("host", "Host", "Host", CardType.F_MINION, cost={Color.GREEN: 3}, race_jp=BS_RACE, bp=400),
    )
    rested_brave = _put(engine, p1, AreaType.BASE, CARD_REGISTRY["white_00_00_04_06"], rested=True)
    rested_non_brave = _put(engine, p1, AreaType.BASE, CARD_REGISTRY["red_00_01_02c_01"], rested=True)

    assert engine.can_bless(rested_brave, host) is True
    assert engine.can_bless(rested_non_brave, host) is False
    engine.bless(rested_brave, host)
    assert has_brave_blessing(host) is True


def test_opponent_hand_field_minion_free_cost_aura_with_core():
    session, p1, p2 = _new_session(4111)
    engine = session.engine

    baral_card = Card(
        id="test_baral",
        name_jp="Baral",
        name_en="Baral",
        type=CardType.F_MINION,
        cost={Color.PURPLE: 2, Color.COLORLESS: 6},
        bp=700,
        dp=2,
        cost_aura=lambda source, target, state: (
            1
            if source.area is AreaType.FIELD
            and target.area is AreaType.HAND
            and target.card.type is CardType.F_MINION
            and target.owner is not source.owner
            and has_core_blessing(source)
            else 0
        ),
    )
    baral = _put(engine, p1, AreaType.FIELD, baral_card)
    opp_minion = _put(
        engine,
        p2,
        AreaType.HAND,
        Card("om", "OM", "OM", CardType.F_MINION, cost={Color.RED: 1, Color.COLORLESS: 1}),
    )
    opp_magic = _put(engine, p2, AreaType.HAND, CARD_REGISTRY["yellow_02_03_00_00"])
    before_magic = engine.effective_cost(p2, opp_magic)

    assert engine.effective_cost(p2, opp_minion) == {Color.RED: 1, Color.COLORLESS: 1}
    core = engine.attach_core_from_outside(baral, source=baral)
    assert core is not None
    assert has_core_blessing(baral) is True
    assert engine.effective_cost(p2, opp_minion) == {Color.RED: 1, Color.COLORLESS: 2}
    assert engine.effective_cost(p2, opp_magic) == before_magic


def test_attach_core_from_outside_triggers_on_bless_and_returns_to_base():
    session, p1, p2 = _new_session(4112)
    engine = session.engine
    on_bless_hits: list[CardInstance] = []

    arthur_card = Card(
        id="test_arthur",
        name_jp="Arthur",
        name_en="Arthur",
        type=CardType.F_MINION,
        cost={Color.PURPLE: 3},
        race_jp=BS_RACE,
        bp=500,
        dp=2,
        effects=[
            EffectSpec(
                EffectTiming.ON_BLESS,
                lambda s, st, ctx: on_bless_hits.append(ctx.target),
                condition=lambda s, st, ctx: s.area is AreaType.FIELD and ctx.source is s,
                official_timing="加護時",
                active_areas=(AreaType.FIELD,),
            )
        ],
    )
    arthur = _put(engine, p1, AreaType.FIELD, arthur_card)
    already_blessed = _put(
        engine,
        p1,
        AreaType.FIELD,
        Card("bl", "BL", "BL", CardType.F_MINION, race_jp=BS_RACE, bp=200),
    )
    existing_core = CardInstance(
        CARD_REGISTRY[CORE_ID],
        p1,
        iid=engine.state.allocate_iid(),
        area=AreaType.BLESSING,
    )
    already_blessed.blessings.append(existing_core)

    summoned_bs = _put(
        engine,
        p1,
        AreaType.FIELD,
        Card("src", "Src", "Src", CardType.F_MINION, race_jp=BS_RACE, bp=100),
    )

    engine.set_policies(_FirstTargetPolicy(), _FirstTargetPolicy())
    attached = attach_core_to_unblessed_bs_minion(summoned_bs, engine.state)
    assert attached is not None
    assert attached.card.id == CORE_ID
    assert attached in arthur.blessings
    assert on_bless_hits == [attached]
    assert engine.effective_bp(arthur) == 800  # 500 + Core(+300)

    # Host retreats or is destroyed -> attached Core returns to Base
    for f in p2.forces:
        f.destroyed = True
    engine.destroy_target(arthur, arthur)
    assert any(mana is attached for mana in p1.base)


def test_ex03_helpers_cover_core_mana_battler_mill_look_trash_and_filters():
    session, p1, p2 = _new_session(4113)
    engine = session.engine
    engine.set_policies(_FirstTargetPolicy(), _FirstTargetPolicy())

    helper_card = Card("helper", "Helper", "Helper", CardType.F_MINION, cost={Color.WHITE: 1, Color.COLORLESS: 2}, printed_color=Color.WHITE, bp=300)
    register_cost_reduction(helper_card, {Color.WHITE, Color.GREEN})
    assert Keyword.COST_REDUCTION in helper_card.keywords
    assert helper_card.cost_reduction_colors == frozenset({Color.WHITE, Color.GREEN})
    helper_ci = _put(engine, p1, AreaType.HAND, helper_card)
    _put(engine, p1, AreaType.FIELD, Card("w", "W", "W", CardType.F_MINION, printed_color=Color.WHITE, bp=100))
    assert engine.effective_cost(p1, helper_ci) == {Color.WHITE: 1, Color.COLORLESS: 1}

    src = _put(engine, p1, AreaType.FIELD, helper_card)
    placed_cores = place_cores_to_base(src, engine.state, 2, rested=True)
    assert len(placed_cores) == 2
    assert all(c.card.id == CORE_ID and c.rested is True and c in p1.base for c in placed_cores)
    assert all_mana_rested(p1) is True

    token1 = _put(engine, p1, AreaType.BASE, Card("t1", "T1", "T1", CardType.MANA_TOKEN))
    converted_core = convert_colorless_mana_to_core(src, engine.state)
    assert converted_core is token1
    assert token1.card.id == CORE_ID

    token2 = _put(engine, p1, AreaType.BASE, Card("t2", "T2", "T2", CardType.MANA_TOKEN))
    src.flags.add("pending_mana_color:PURPLE")
    colored = convert_colorless_mana_to_chosen_color(
        src,
        engine.state,
        allowed_colors=(Color.RED, Color.YELLOW, Color.PURPLE),
    )
    assert colored is token2
    assert engine._mana_color_of(token2) is Color.PURPLE
    assert base_mana_color_count(p1, engine.state, Color.PURPLE) == 1

    place_base_calls: list[CardInstance] = []
    battler_card = Card(
        id="test_battler",
        name_jp="Test Battler",
        name_en="Test Battler",
        type=CardType.B_MINION,
        race_jp=CARD_BATTLER_RACE,
        mana_color=Color.GREEN,
        effects=[
            EffectSpec(
                EffectTiming.ON_PLACE_BASE,
                lambda s, st, ctx: place_base_calls.append(s),
                condition=lambda s, st, ctx: ctx.source is s and s.area is AreaType.BASE,
                official_timing="配置時",
                active_areas=(AreaType.BASE,),
            )
        ],
    )
    b_hand = _put(engine, p1, AreaType.HAND, battler_card)
    placed_b = place_card_battler_base_minion_from_hand(src, engine.state, rested=True)
    assert placed_b is b_hand
    assert b_hand in p1.base and b_hand.rested is True
    assert place_base_calls == [b_hand]

    # Mill + look_top1 + look_top_n + optional_rest_own_force + return_trash_magic
    d1 = _put(engine, p2, AreaType.DECK, Card("d1", "D1", "D1", CardType.F_MINION))
    d2 = _put(engine, p2, AreaType.DECK, Card("d2", "D2", "D2", CardType.F_MINION))
    milled = mill_opponent_top(src, engine.state, 2)
    assert milled == [d1, d2] and d1 in p2.trash and d2 in p2.trash

    top_cost3 = _put(engine, p1, AreaType.DECK, Card("c3", "C3", "C3", CardType.F_MINION, cost={Color.YELLOW: 3}))
    top_cost2 = _put(engine, p1, AreaType.DECK, Card("c2", "C2", "C2", CardType.F_MINION, cost={Color.YELLOW: 2}))
    picked1 = look_top_one_add_if_matches(src, engine.state, lambda c: sum(c.card.cost.values()) == 2)
    assert picked1 is None and p1.deck[-1] is top_cost3 and p1.deck[0] is top_cost2
    picked2 = look_top_one_add_if_matches(src, engine.state, lambda c: sum(c.card.cost.values()) == 2)
    assert picked2 is top_cost2 and top_cost2 in p1.hand

    p1.deck.clear()
    other_d = _put(engine, p1, AreaType.DECK, Card("x1", "X1", "X1", CardType.F_MINION))
    y_magic = _put(engine, p1, AreaType.DECK, CARD_REGISTRY["yellow_02_03_00_00"])
    other_d2 = _put(engine, p1, AreaType.DECK, Card("x2", "X2", "X2", CardType.F_MINION))
    picked_n = look_top_n_pick_to_hand(
        src,
        engine.state,
        top_n=3,
        target_kind="top3_card",
        filter_fn=lambda c: c.card.type is CardType.MAGIC and engine._card_color(c.card) is Color.YELLOW,
    )
    assert picked_n is y_magic and y_magic in p1.hand
    assert set(p1.deck) == {other_d, other_d2}

    rested_f = optional_rest_own_force(src, engine.state)
    assert rested_f is not None and rested_f.rested is True

    p1.hand.remove(y_magic)
    p1.trash.append(y_magic)
    y_magic.area = AreaType.TRASH
    returned = return_trash_magic_to_hand(src, engine.state, color=Color.YELLOW)
    assert returned is y_magic and y_magic in p1.hand

    # force_max_life and requires_unblessed effect target filters
    f_low = p1.forces[0]
    f_low.life = 2
    f_high = p1.forces[1]
    f_high.life = 4
    eff_force = EffectSpec(EffectTiming.ON_SUMMON, lambda *_: None, target_kind="ally_force", params={"force_max_life": 2})
    assert effect_target_filter(engine, eff_force)(f_low) is True
    assert effect_target_filter(engine, eff_force)(f_high) is False

    unblessed = _put(engine, p1, AreaType.FIELD, Card("ub", "UB", "UB", CardType.F_MINION, race_jp=BS_RACE))
    blessed = _put(engine, p1, AreaType.FIELD, Card("bl2", "BL2", "BL2", CardType.F_MINION, race_jp=BS_RACE))
    b_tok = CardInstance(CARD_REGISTRY[CORE_ID], p1, iid=engine.state.allocate_iid(), area=AreaType.BLESSING)
    blessed.blessings.append(b_tok)
    eff_unblessed = EffectSpec(EffectTiming.ON_SUMMON, lambda *_: None, target_kind="other_ally_minion", params={"requires_unblessed": True})
    flt = effect_target_filter(engine, eff_unblessed, source=src)
    assert flt(unblessed) is True and flt(blessed) is False

    # destroyed_group & is_representative_destroy helpers
    d_ctx = Context(controller=p1, target=unblessed, destroyed_group=(unblessed, blessed))
    grp = destroyed_group(d_ctx)
    assert grp == (unblessed, blessed)
    assert is_representative_destroy(grp, d_ctx) is True
    assert is_representative_destroy([blessed], d_ctx) is False
    assert has_race(unblessed, BS_RACE) is True
    assert has_any_blessing(blessed) is True


def test_session_mana_colors_dynamic_counts_base_cap_and_trash_replacement():
    session, p1, p2 = _new_session(4114)
    engine = session.engine

    color_eff = EffectSpec(
        EffectTiming.MOVE_TO_BASE,
        lambda *_: None,
        target_kind="ally_colorless_nonminion_mana",
        params={"choose_mana_color": True, "allowed_mana_colors": ("RED", "YELLOW", "PURPLE")},
    )
    session._prompt_mana_color_choice(p1, None, color_eff)
    assert [opt["manaColor"] for opt in session.prompt["options"]] == ["RED", "YELLOW", "PURPLE"]

    session.prompt = None
    src = _put(engine, p1, AreaType.FIELD, Card("dyn", "Dyn", "Dyn", CardType.F_MINION, dp=2))
    _put(engine, p1, AreaType.FIELD, Card("e1", "E1", "E1", CardType.F_MINION, bp=200, dp=1))
    _put(engine, p2, AreaType.FIELD, Card("e2", "E2", "E2", CardType.F_MINION, bp=200, dp=1))
    _put(engine, p2, AreaType.FIELD, Card("e3", "E3", "E3", CardType.F_MINION, bp=200, dp=1))

    blessed_eff = EffectSpec(
        EffectTiming.ON_ATTACK,
        lambda *_: None,
        target_kind="enemy_minion",
        params={"exact_target_count_from_own_blessed_minions": True},
    )
    assert session._target_count_for_effect(p1, blessed_eff, source_ci=src) == 0

    b_core = CardInstance(CARD_REGISTRY[CORE_ID], p1, iid=engine.state.allocate_iid(), area=AreaType.BLESSING)
    src.blessings.append(b_core)
    assert session._target_count_for_effect(p1, blessed_eff, source_ci=src) == 1

    # Zero count trigger defers cleanly without prompting
    pending_zero = type("P", (), {"trigger": EffectSpec(
        EffectTiming.ON_ATTACK, lambda *_: None, target_kind="enemy_minion",
        params={"exact_target_count_from_own_min_dp": 5},
    ), "instance": src, "context": Context(controller=p1, source=src)})()
    assert session._defer_trigger_choice(pending_zero) is False

    # Base cap calculation for place_outside_base_amount (3 Cores when Base already has 8 -> 1 replacement)
    while len(p1.base) < 8:
        _put(engine, p1, AreaType.BASE, CardInstance(CARD_REGISTRY[CORE_ID], p1).card)
    cores_eff = EffectSpec(EffectTiming.ON_DESTROY, lambda *_: None, params={"place_outside_base_amount": 3})
    assert session._generated_base_replacement_count(p1, cores_eff) == 1

    # Return-from-Trash replacement enters Field when add_to_hand is called
    gerard_like = Card(
        id="test_gerard",
        name_jp="Gerard",
        name_en="Gerard",
        type=CardType.F_MINION,
        cost={Color.YELLOW: 1},
        bp=600,
        dp=2,
        effects=[
            EffectSpec(
                EffectTiming.ON_RETURN_TO_HAND,
                lambda *_: None,
                params={"return_from_trash_enters_field": True},
                active_areas=(AreaType.TRASH,),
            )
        ],
    )
    g_trash = _put(engine, p1, AreaType.TRASH, gerard_like)
    assert engine.add_to_hand(p1, g_trash, from_area=AreaType.TRASH) is True
    assert g_trash in p1.field and g_trash.area is AreaType.FIELD
    assert g_trash not in p1.hand and g_trash not in p1.trash


def test_on_blocked_interactive_session_prompt_rests_target():
    session, p1, p2 = _new_session(4115)
    engine = session.engine
    for f in p2.forces:
        f.destroyed = True

    def rest_one_enemy(source: CardInstance, state, _ctx: Context) -> None:
        targets = state.engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
        for target in targets:
            state.engine.rest_target(target)

    atk_card = Card(
        id="test_session_on_blocked",
        name_jp="Blocked Session",
        name_en="Blocked Session",
        type=CardType.F_MINION,
        cost={Color.GREEN: 1},
        bp=600,
        dp=1,
        effects=[
            EffectSpec(
                EffectTiming.ON_BLOCKED,
                rest_one_enemy,
                condition=lambda s, st, ctx: (
                    s.area is AreaType.FIELD and st.active is s.owner and ctx.source is s
                ),
                target_kind="enemy_minion",
                min_targets=1,
                max_targets=1,
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            )
        ],
    )
    atk = _put(engine, p1, AreaType.FIELD, atk_card)
    blk = _put(engine, p2, AreaType.FIELD, Card("blk2", "Blk2", "Blk2", CardType.F_MINION, bp=200, dp=1))
    bystander = _put(engine, p2, AreaType.FIELD, Card("by", "By", "By", CardType.F_MINION, bp=200, dp=1))

    session._prompt_main_action()
    atk_opt = next(
        k for k, action in session._options.items()
        if action.kind == "attack" and action.payload.get("attacker_iid") == atk.iid
    )
    state = session.choose(session.prompt["id"], atk_opt)
    p2_opt = next(k for k, target in session._options.items() if getattr(target, "ref", None) is p2)
    state = session.choose(state["prompt"]["id"], p2_opt)
    for _ in range(2):
        pass_opt = next(k for k, act in session._options.items() if getattr(act, "kind", None) == "flash_pass")
        state = session.choose(state["prompt"]["id"], pass_opt)
    blk_opt = next(k for k, target in session._options.items() if target is blk)
    state = session.choose(state["prompt"]["id"], blk_opt)

    assert state["prompt"]["kind"] == "effect_target"
    by_opt = next(k for k, target in session._options.items() if target is bystander)
    state = session.choose(state["prompt"]["id"], by_opt)
    assert bystander.rested is True
    assert state["prompt"]["kind"] == "main_action"


def test_exact_target_count_from_own_min_dp_includes_entering_summon():
    session, p1, p2 = _new_session(4116)
    engine = session.engine

    summoner_card = Card(
        id="test_min_dp_summon",
        name_jp="MinDP",
        name_en="MinDP",
        type=CardType.F_MINION,
        cost={Color.BLUE: 1},
        bp=500,
        dp=2,
        effects=[
            EffectSpec(
                EffectTiming.ON_SUMMON,
                lambda *_: None,
                condition=lambda s, st, ctx: ctx.source is s,
                target_kind="enemy_minion",
                params={"exact_target_count_from_own_min_dp": 2, "max_dp": 1},
                active_areas=(AreaType.FIELD,),
            )
        ],
    )
    summoner_hand = _put(engine, p1, AreaType.HAND, summoner_card)
    _put(engine, p1, AreaType.BASE, CardInstance(CARD_REGISTRY["blue_00_01_00_00"], p1).card)
    _put(engine, p2, AreaType.FIELD, Card("e_dp1", "E", "E", CardType.F_MINION, dp=1, bp=100))
    _put(engine, p2, AreaType.FIELD, Card("e_dp1_b", "Eb", "Eb", CardType.F_MINION, dp=1, bp=100))

    play_action = Action(kind="play_card", payload={"iid": summoner_hand.iid})
    assert session._target_count_for_action(play_action, p1) == 1
    assert session._action_needs_effect_target(play_action, p1) is True


def test_dp_damage_triggers_distinguish_player_vs_force_and_turn_ownership():
    session, p1, p2 = _new_session(4117)
    engine = session.engine
    events: list[tuple[str, str, int]] = []

    observer_card = Card(
        id="test_dp_observer",
        name_jp="DP Observer",
        name_en="DP Observer",
        type=CardType.F_MINION,
        cost={Color.YELLOW: 1},
        bp=500,
        dp=1,
        effects=[
            EffectSpec(
                EffectTiming.ON_DAMAGE_PLAYER,
                lambda s, st, ctx: events.append(("player", getattr(ctx, "damage_kind", ""), getattr(ctx, "damage_amount", 0))),
                condition=lambda s, st, ctx: (
                    s.area is AreaType.FIELD
                    and st.active is not s.owner
                    and ctx.target is s.owner
                    and isinstance(ctx.source, CardInstance)
                    and ctx.source.owner is not s.owner
                    and getattr(ctx, "damage_kind", None) == "minion_dp"
                ),
                official_timing="相手のターン",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_DAMAGE_FORCE,
                lambda s, st, ctx: events.append(("force", getattr(ctx, "damage_kind", ""), getattr(ctx, "damage_amount", 0))),
                condition=lambda s, st, ctx: (
                    s.area is AreaType.FIELD
                    and st.active is not s.owner
                    and getattr(ctx, "damage_kind", None) == "minion_dp"
                ),
                official_timing="相手のターン",
                active_areas=(AreaType.FIELD,),
            ),
        ],
    )
    _put(engine, p1, AreaType.FIELD, observer_card)
    opp_atk = _put(engine, p2, AreaType.FIELD, Card("oa", "OA", "OA", CardType.F_MINION, bp=500, dp=2))
    p1.life = 8
    engine.state.active_idx = 1

    engine._damage_player(p1, 1, opp_atk, damage_kind="effect")
    assert events == []
    engine._damage_player(p1, 2, opp_atk, damage_kind="minion_dp")
    assert events == [("player", "minion_dp", 2)]
    engine._damage_force(p1.forces[0], 1, opp_atk, damage_kind="minion_dp")
    assert events == [("player", "minion_dp", 2), ("force", "minion_dp", 1)]


def test_session_interactive_retreat_choose_restricted_mana_color():
    session, p1, p2 = _new_session(4118)
    engine = session.engine
    for f in p2.forces:
        f.destroyed = True

    retreater_card = Card(
        id="test_miks",
        name_jp="Miks",
        name_en="Miks",
        type=CardType.F_MINION,
        cost={},
        bp=300,
        dp=1,
        effects=[
            EffectSpec(
                EffectTiming.MOVE_TO_BASE,
                lambda source, state, _ctx: convert_colorless_mana_to_chosen_color(
                    source,
                    state,
                    allowed_colors=(Color.RED, Color.YELLOW, Color.PURPLE),
                ),
                condition=lambda source, _state, ctx: (
                    ctx.source is source
                    and source.area is AreaType.BASE
                    and any(
                        m.card.type not in (CardType.F_MINION, CardType.B_MINION)
                        and engine._mana_color_of(m) is Color.COLORLESS
                        for m in source.owner.base
                    )
                ),
                target_kind="ally_colorless_nonminion_mana",
                min_targets=1,
                max_targets=1,
                params={"choose_mana_color": True, "allowed_mana_colors": ("RED", "YELLOW", "PURPLE")},
                official_timing="後退時",
                active_areas=(AreaType.BASE,),
            )
        ],
    )
    miks = _put(engine, p1, AreaType.FIELD, retreater_card)
    token = _put(engine, p1, AreaType.BASE, Card("mt", "MT", "MT", CardType.MANA_TOKEN))

    session._prompt_main_action()
    retreat_opt = next(
        k for k, act in session._options.items()
        if act.kind == "move_card"
        and act.payload.get("iid") == miks.iid
        and act.payload.get("direction") == "field_to_base"
    )
    state = session.choose(session.prompt["id"], retreat_opt)
    assert state["prompt"]["choiceKind"] == "ally_colorless_nonminion_mana"
    mana_opt = next(k for k, target in session._options.items() if target is token)
    state = session.choose(state["prompt"]["id"], mana_opt)
    assert state["prompt"]["choiceKind"] == "mana_color"
    assert [opt["manaColor"] for opt in state["prompt"]["options"]] == ["RED", "YELLOW", "PURPLE"]
    yellow_opt = next(k for k, color in session._options.items() if color is Color.YELLOW)
    state = session.choose(state["prompt"]["id"], yellow_opt)
    assert engine._mana_color_of(token) is Color.YELLOW
    assert state["prompt"]["kind"] == "main_action"


def test_compound_summon_timing_is_suppressed_without_swallowing_other_headers():
    session, p1, p2 = _new_session(4119)
    engine = session.engine
    _put(engine, p1, AreaType.FIELD, CARD_REGISTRY["blue_02_01_EX03_00"])
    silica = CARD_REGISTRY["colorless_01_02_02c_00"]
    compound = next(
        effect for effect in silica.effects
        if effect.timing is EffectTiming.ON_SUMMON and effect.official_timing == "召喚時＆スイッチ"
    )
    entered = _put(engine, p2, AreaType.FIELD, silica)
    assert sum(silica.cost.values()) <= 2
    assert engine.is_summon_effect_suppressed(entered, EffectTiming.ON_SUMMON, compound) is True

    def labeled(timing: str, condition: str = ""):
        return EffectSpec(
            EffectTiming.ON_SUMMON,
            lambda _source, _state, _ctx: None,
            official_timing=timing,
            official_condition=condition,
        )

    cheap = _put(
        engine,
        p2,
        AreaType.FIELD,
        Card("cheap_compound", "Cheap", "Cheap", CardType.F_MINION, cost={Color.BLUE: 2}, bp=100, dp=1),
    )
    assert engine.is_summon_effect_suppressed(cheap, EffectTiming.ON_SUMMON, labeled("召喚時＆スイッチ")) is True
    assert engine.is_summon_effect_suppressed(cheap, EffectTiming.ON_SUMMON, labeled("常時")) is False
    assert engine.is_summon_effect_suppressed(cheap, EffectTiming.ON_SUMMON, labeled("進化")) is False
    assert engine.is_summon_effect_suppressed(cheap, EffectTiming.ON_SUMMON, labeled("スイッチ：黒の剣士")) is False
    assert engine.is_summon_effect_suppressed(cheap, EffectTiming.ON_SUMMON, labeled("常時：召喚時")) is False
    assert engine.is_summon_effect_suppressed(
        cheap,
        EffectTiming.ON_SUMMON,
        labeled("召喚時＆スイッチ", "連携：「カードバトラー」"),
    ) is False

    costly = _put(
        engine,
        p2,
        AreaType.FIELD,
        Card("costly_compound", "Costly", "Costly", CardType.F_MINION, cost={Color.BLUE: 3}, bp=100, dp=1),
    )
    assert engine.is_summon_effect_suppressed(costly, EffectTiming.ON_SUMMON, labeled("召喚時＆スイッチ")) is False

    ran: list[str] = []
    runner = _put(
        engine,
        p2,
        AreaType.FIELD,
        Card(
            "compound_runner",
            "Runner",
            "Runner",
            CardType.F_MINION,
            cost={Color.COLORLESS: 1},
            bp=100,
            dp=1,
            effects=[
                EffectSpec(
                    EffectTiming.ON_SUMMON,
                    lambda _source, _state, _ctx: ran.append("compound"),
                    condition=lambda source, _state, ctx: ctx.source is source and source.area is AreaType.FIELD,
                    official_timing="召喚時＆スイッチ",
                    active_areas=(AreaType.FIELD,),
                )
            ],
        ),
    )
    engine._emit_summon(p2, runner)
    engine.triggers.resolve_all()
    assert ran == []


def test_orion_mill_resolves_after_leaving_field():
    from zz.ex03_cards.blue_07_01_EX03_00 import _mill_opponent_ten

    session, p1, p2 = _new_session(4120, card_id="blue_07_01_EX03_00")
    engine = session.engine
    orion = _put(engine, p1, AreaType.TRASH, CARD_REGISTRY["blue_07_01_EX03_00"])
    p2.life = 3
    p2.deck.clear()
    for index in range(12):
        _put(engine, p2, AreaType.DECK, Card(f"mill_{index}", "Mill", "Mill", CardType.MAGIC))
    _mill_opponent_ten(orion, engine.state, Context(controller=p1, source=orion))
    assert orion.area is AreaType.TRASH
    assert len(p2.deck) == 2
    assert len(p2.trash) == 10


def test_orion_followup_destroy_skips_destroy_protected_minions():
    session, p1, p2 = _new_session(4121, card_id="blue_07_01_EX03_01")
    engine = session.engine
    orion = _put(engine, p1, AreaType.FIELD, CARD_REGISTRY["blue_07_01_EX03_01"], rested=True)
    attack = next(effect for effect in orion.card.effects if effect.timing is EffectTiming.ON_ATTACK)
    assert attack.params["followup_protection_operation"] == "destroy"

    def protect_self_from_destroy(protector, target, operation, _state):
        return protector is target and operation == "destroy"

    protected = _put(
        engine,
        p2,
        AreaType.FIELD,
        Card(
            "destroy_ward",
            "Ward",
            "Ward",
            CardType.F_MINION,
            cost={Color.BLUE: 1},
            bp=200,
            dp=1,
            effect_protection=protect_self_from_destroy,
        ),
    )
    legal = _put(
        engine,
        p2,
        AreaType.FIELD,
        Card("legal_destroy", "Legal", "Legal", CardType.F_MINION, cost={Color.BLUE: 2}, bp=200, dp=1),
    )
    expensive = _put(
        engine,
        p2,
        AreaType.FIELD,
        Card("expensive", "Expensive", "Expensive", CardType.F_MINION, cost={Color.BLUE: 4}, bp=200, dp=1),
    )
    force = next(item for item in p1.forces if not item.destroyed)
    force.rested = False
    session._pending_effect = {
        "mode": "trigger_deferred",
        "player": p1,
        "source": orion,
        "effect": attack,
        "context": Context(controller=p1, source=orion),
    }
    session._finish_pending_effect(force)
    assert session.prompt is not None
    assert session.prompt["choiceKind"] == "enemy_minion_cost_at_most_3"
    prompted = [target for target in session._options.values() if isinstance(target, CardInstance)]
    assert legal in prompted
    assert protected not in prompted
    assert expensive not in prompted

    session._finish_pending_effect(legal)
    assert protected in p2.field
    assert expensive in p2.field
    assert legal not in p2.field
    assert force.rested is True
    assert orion.rested is False


def _choose_cards(session: GameSession, cards: list[CardInstance]) -> dict:
    options = {
        option.get("cardIid"): option["id"]
        for option in session.prompt["options"]
        if option.get("cardIid") is not None
    }
    ids = [options[card.iid] for card in cards]
    result = session.choose(session.prompt["id"], ids[0], {"selectedOptionIds": ids})
    assert result.get("error") is None, result.get("error")
    return result


def _colored_mana(engine, owner: Player, name: str, color: Color) -> CardInstance:
    return _put(
        engine,
        owner,
        AreaType.BASE,
        Card(name, name, name, CardType.B_MINION, printed_color=color, mana_color=color),
    )


def test_place_base_enqueues_only_source_effects_with_captured_context():
    session, p1, _p2 = _new_session(4201)
    engine = session.engine
    engine.set_policies(_FirstTargetPolicy(), _FirstTargetPolicy())
    listener_hits: list[CardInstance] = []
    placed_hits: list[CardInstance] = []
    listener = _put(
        engine,
        p1,
        AreaType.FIELD,
        Card(
            "place_listener",
            "Listener",
            "Listener",
            CardType.F_MINION,
            bp=200,
            effects=[
                EffectSpec(
                    EffectTiming.ON_PLACE_BASE,
                    lambda source, _state, _ctx: listener_hits.append(source),
                    active_areas=(AreaType.FIELD,),
                )
            ],
        ),
    )
    _put(engine, p1, AreaType.FIELD, CARD_REGISTRY["colorless_05_02_01_05"])
    battler = _put(
        engine,
        p1,
        AreaType.HAND,
        Card(
            "placed_battler",
            "Battler",
            "Battler",
            CardType.B_MINION,
            race_jp=CARD_BATTLER_RACE,
            effects=[
                EffectSpec(
                    EffectTiming.ON_PLACE_BASE,
                    lambda source, _state, ctx: placed_hits.append(ctx.effect_source),
                    condition=lambda source, _state, ctx: ctx.source is source,
                    active_areas=(AreaType.BASE,),
                )
            ],
        ),
    )
    src = _put(engine, p1, AreaType.FIELD, Card("placer", "Placer", "Placer", CardType.F_MINION, bp=200))
    placed = place_card_battler_base_minion_from_hand(src, engine.state, rested=True)
    assert placed is battler and battler in p1.base
    assert placed_hits == [battler]
    assert listener_hits == []
    assert listener in p1.field


def test_purple_base_discard_uses_keyword_arguments():
    from zz.pc04_cards.purple_00_00_04_05 import _discard_one_from_top_three

    session, p1, _p2 = _new_session(4202)
    engine = session.engine
    engine.set_policies(_FirstTargetPolicy(), _FirstTargetPolicy())
    source = _put(engine, p1, AreaType.BASE, CARD_REGISTRY["purple_00_00_04_05"])
    keeper = _put(engine, p1, AreaType.DECK, Card("keep", "Keep", "Keep", CardType.MAGIC))
    chosen = _put(engine, p1, AreaType.DECK, Card("bs", "BS", "BS", CardType.F_MINION, race_jp="BS"))
    _put(engine, p1, AreaType.DECK, Card("tail", "Tail", "Tail", CardType.MAGIC))
    p1.deck.remove(keeper)
    p1.deck.remove(chosen)
    p1.deck[:0] = [keeper, chosen]
    _discard_one_from_top_three(source, engine.state, Context(controller=p1, source=source))
    assert chosen in p1.trash and chosen not in p1.deck
    assert keeper in p1.deck


def test_penetrate_spill_waits_until_defeated_blocker_leaves_field():
    session, p1, p2 = _new_session(4203)
    engine = session.engine
    for force in p2.forces:
        force.destroyed = True
    attacker = _put(
        engine,
        p1,
        AreaType.FIELD,
        Card("pen", "Pen", "Pen", CardType.F_MINION, bp=500, dp=3, keywords=[Keyword.PENETRATE]),
    )
    blocker = _put(engine, p2, AreaType.FIELD, Card("blk", "Blk", "Blk", CardType.F_MINION, bp=100, dp=1))
    order: list[tuple[str, AreaType]] = []
    original_destroy = engine._destroy
    original_spill = engine._apply_penetrate_spill_to_original_target

    def destroy_wrap(*args, **kwargs):
        order.append(("destroy", args[0].area))
        return original_destroy(*args, **kwargs)

    def spill_wrap(*args, **kwargs):
        order.append(("spill", blocker.area))
        return original_spill(*args, **kwargs)

    engine._destroy = destroy_wrap
    engine._apply_penetrate_spill_to_original_target = spill_wrap
    life_before = p2.life
    engine._resolve_attack_after_flash(attacker, AttackTarget(AttackTargetKind.PLAYER, p2), blocker)
    spill_at = next(index for index, item in enumerate(order) if item[0] == "spill")
    assert order[spill_at] == ("spill", AreaType.TRASH)
    assert any(item[0] == "destroy" for item in order[:spill_at])
    assert blocker.area is AreaType.TRASH and blocker not in p2.field
    assert p2.life < life_before


def test_colorless_11_magic_block_is_field_only_and_aura_is_distinct():
    session, p1, p2 = _new_session(4204)
    engine = session.engine
    god = _put(engine, p1, AreaType.FIELD, CARD_REGISTRY["colorless_11_01_EX03_00"])
    magic = _put(engine, p2, AreaType.HAND, Card("magic", "Magic", "Magic", CardType.MAGIC))
    for color in (Color.RED, Color.WHITE, Color.PURPLE):
        _colored_mana(engine, p1, f"mana-{color.name}", color)
    assert opponent_magic_untargetable(god, magic, engine.state) is False
    p1.field.remove(god)
    god.area = AreaType.BASE
    p1.base.append(god)
    assert opponent_magic_untargetable(god, magic, engine.state) is True
    p1.base.remove(god)
    god.area = AreaType.TRASH
    p1.trash.append(god)
    assert opponent_magic_untargetable(god, magic, engine.state) is True

    victim = _put(engine, p2, AreaType.FIELD, Card("victim", "Victim", "Victim", CardType.F_MINION, bp=100))
    god.area = AreaType.FIELD
    p1.trash.remove(god)
    p1.field.append(god)
    effects = engine.card_active_effects(victim)
    aura = next(effect for effect in effects if effect["kind"] == "cannot_activate_aura")
    assert aura["sourceType"] == "card" and aura["sourceCardId"] == "colorless_11_01_EX03_00"
    assert all(effect["kind"] != "cannot_activate" or effect.get("duration") for effect in effects)
    app_js = open(r"D:\Zenonzard_game\work\ex03_hybrid_prod\zz\web\static\app.js", encoding="utf-8").read()
    assert "cannot_activate_aura: \"不能变为激活状态\"" in app_js
    assert "cannot_activate_aura: \"アクティブにならない\"" in app_js
    assert "cannot_activate_aura: \"Cannot become active\"" in app_js


def test_triggered_own_turn_text_is_not_suppressed_and_zone_tags_carry_forward():
    session, p1, _p2 = _new_session(4205)
    netherd = CardInstance(CARD_REGISTRY["purple_08_01_EX03_00"], p1, iid=session.engine.state.allocate_iid())
    attack = next(effect for effect in netherd.card.effects if effect.timing is EffectTiming.ON_ATTACK)
    fields = session._effect_text_fields(netherd, attack)
    assert "デーモン" in fields["effectTextJp"] or "アタック" in fields["effectTextJp"]
    assert "自己回合" in fields["effectTextZh"] or "Demon" in fields["effectTextZh"] or "攻击" in fields["effectTextZh"]
    assert "On Your Turn" in fields["effectTextEn"] or "Demon" in fields["effectTextEn"]

    sophia = CardInstance(CARD_REGISTRY["yellow_05_01_EX03_00"], p1, iid=session.engine.state.allocate_iid())
    damage = next(effect for effect in sophia.card.effects if effect.timing is EffectTiming.ON_DAMAGE_PLAYER)
    damage_fields = session._effect_text_fields(sophia, damage)
    assert damage_fields.get("effectTextJp")
    assert "自分のターン" in damage_fields["effectTextJp"] or "マジック" in damage_fields["effectTextJp"]
    assert damage_fields.get("effectTextZh")
    assert "自己回合" in damage_fields["effectTextZh"] or "Magic" in damage_fields["effectTextZh"]

    segments = session._effect_text_segments("【召喚時】\nドロー。\n《ベース》\n【後退時】\n変更する。")
    assert segments[0][1].startswith("【召喚時】")
    assert "《ベース》" not in segments[0][1]
    assert segments[1][1].startswith("《ベース》") and "【後退時】" in segments[1][1]
    english = session._effect_text_segments("[When Summoned]\nDraw.\n<Base>\n[When Retreating]\nChange.")
    assert english[1][1].startswith("<Base>") and "[When Retreating]" in english[1][1]


def test_place_cores_ejects_distinct_replacements_before_any_core_is_appended():
    session, p1, _p2 = _new_session(4206)
    engine = session.engine
    engine.set_policies(_FirstTargetPolicy(), _FirstTargetPolicy())
    src = _put(engine, p1, AreaType.FIELD, Card("core-src", "Src", "Src", CardType.F_MINION))
    for size in (8, 9, 10):
        p1.base.clear()
        originals = [
            _colored_mana(engine, p1, f"cap-{size}-{index}", Color.RED)
            for index in range(size)
        ]
        placed = place_cores_to_base(src, engine.state, 3, rested=True)
        assert len(placed) == 3
        assert all(card in p1.base and card.card.id == CORE_ID for card in placed)
        assert len(p1.base) == 10
        assert all(card not in placed for card in originals[: min(3, size + 3 - 10)])


def test_white_09_session_base_cap_checks_mana_before_consuming_replacements():
    for base_size, green_count in ((8, 0), (9, 0), (10, 0), (8, 2), (9, 2), (10, 2)):
        session, p1, p2 = _new_session(4300 + base_size * 10 + green_count)
        engine = session.engine
        whites = [_colored_mana(engine, p1, f"w-{base_size}-{green_count}-{i}", Color.WHITE) for i in range(2)]
        for index in range(green_count):
            _colored_mana(engine, p1, f"g-{base_size}-{green_count}-{index}", Color.GREEN)
        fillers = []
        while len(p1.base) < base_size:
            fillers.append(_colored_mana(engine, p1, f"f-{base_size}-{green_count}-{len(p1.base)}", Color.RED))
        enemies = [
            _put(engine, p2, AreaType.FIELD, Card(f"e-{base_size}-{green_count}-{i}", "E", "E", CardType.F_MINION, bp=100))
            for i in range(5)
        ]
        ragna = _put(engine, p1, AreaType.HAND, CARD_REGISTRY["white_09_01_EX03_00"])
        engine.summon_from_hand(p1, ragna)
        assert session.prompt is not None, (base_size, green_count)
        needed = min(3, max(0, base_size + 3 - 10))
        if green_count >= 2:
            assert session.prompt["choiceKind"] == "enemy_minion"
            _choose_cards(session, enemies)
            assert session.prompt["choiceKind"] == "ally_base"
        else:
            assert session.prompt["choiceKind"] == "ally_base"
        replacements = (whites + fillers)[:needed]
        _choose_cards(session, replacements)
        cores = [card for card in p1.base if card.card.id == CORE_ID]
        assert len(cores) == 3 and all(card.rested for card in cores)
        assert all(card not in p1.base for card in replacements)
        assert all(enemy.rested is (green_count >= 2) for enemy in enemies)


def test_resolver_contract_filters_rest_protection_for_direct_engine():
    session, p1, p2 = _new_session(4208)
    engine = session.engine
    engine.set_policies(_FirstTargetPolicy(), _FirstTargetPolicy())

    def protect_rest(protector, target, operation, _state):
        return protector is target and operation == "rest"

    source = _put(engine, p1, AreaType.FIELD, CARD_REGISTRY["white_09_01_EX03_00"])
    protected = _put(
        engine,
        p2,
        AreaType.FIELD,
        Card("ward", "Ward", "Ward", CardType.F_MINION, bp=100, effect_protection=protect_rest),
    )
    legal = _put(engine, p2, AreaType.FIELD, Card("open", "Open", "Open", CardType.F_MINION, bp=100))
    effect = next(item for item in source.card.effects if item.timing is EffectTiming.ON_SUMMON)
    assert effect.params["protection_operation"] == "rest"
    for mana_index in range(2):
        _colored_mana(engine, p1, f"green-contract-{mana_index}", Color.GREEN)
    ctx = Context(controller=p1, source=source)
    with engine.effect_target_context(source, effect, ctx):
        selected = engine.select_target(p1, "enemy_minion", 1, 1, source=source)
    assert selected == [legal]
    assert protected not in selected
    eligible = session._eligible_targets(p1, "enemy_minion", None, effect, source_ci=source)
    assert legal in eligible and protected not in eligible


def test_surgical_card_callbacks_and_declared_contracts():
    from zz.ex03_cards.green_06_01_EX03_00 import _own_flying_minion_summoned
    from zz.ex03_cards.red_06_01_EX03_00 import _activate_cores_and_matching_mana
    from zz.ex03_cards.red_08_01_EX03_00 import _destroy_low_bp_enemy_and_draw, _rest_force_to_refresh_self
    from zz.ex03_cards.white_08_01_EX03_00 import _activate_bs_then_cores_and_white
    from zz.ex03_cards.white_09_01_EX03_00 import _activate_cheap_bs
    from zz.ex03_cards.yellow_02_01_EX03_01 import _own_cost_two_destroyed
    from zz.ex03_cards.yellow_05_01_EX03_00 import _summon_cost_two_and_shuffle

    session, p1, p2 = _new_session(4209)
    engine = session.engine
    engine.set_policies(_FirstTargetPolicy(), _FirstTargetPolicy())
    assert CARD_REGISTRY["green_04_01_EX03_00"].effects[-1].params["protection_operation"] == "rest"
    assert next(
        effect.params["protection_operation"]
        for effect in CARD_REGISTRY["green_07_01_EX03_00"].effects
        if effect.timing is EffectTiming.ON_BLOCKED
    ) == "rest"
    assert next(
        effect.params["protection_operation"]
        for effect in CARD_REGISTRY["green_10_01_EX03_00"].effects
        if effect.timing is EffectTiming.ON_BLOCKED
    ) == "rest"

    hercules = _put(engine, p1, AreaType.FIELD, CARD_REGISTRY["green_06_01_EX03_00"])
    assert _own_flying_minion_summoned(
        hercules, engine.state, Context(controller=p1, source=hercules),
    ) is True

    departed = _put(engine, p1, AreaType.TRASH, CARD_REGISTRY["red_06_01_EX03_00"])
    core = _put(engine, p1, AreaType.BASE, CARD_REGISTRY[CORE_ID], rested=True)
    _activate_cores_and_matching_mana(departed, engine.state, Context(controller=p1, source=departed))
    assert core.rested is False

    gundinos = _put(engine, p1, AreaType.TRASH, CARD_REGISTRY["red_08_01_EX03_00"])
    low = _put(engine, p2, AreaType.FIELD, Card("low", "Low", "Low", CardType.F_MINION, bp=100, dp=1))
    _colored_mana(engine, p1, "red-mana", Color.RED)
    _destroy_low_bp_enemy_and_draw(gundinos, engine.state, Context(controller=p1, source=gundinos))
    assert low.area is AreaType.TRASH
    force = next(item for item in p1.forces if not item.destroyed)
    force.rested = False
    _colored_mana(engine, p1, "blue-mana-a", Color.BLUE)
    _colored_mana(engine, p1, "blue-mana-b", Color.BLUE)
    _rest_force_to_refresh_self(gundinos, engine.state, Context(controller=p1, source=gundinos))
    assert force.rested is True and gundinos.area is AreaType.TRASH

    nauman = _put(engine, p1, AreaType.TRASH, CARD_REGISTRY["white_08_01_EX03_00"])
    bs = _put(engine, p1, AreaType.FIELD, Card("bs", "BS", "BS", CardType.F_MINION, race_jp="BS"), rested=True)
    white = _colored_mana(engine, p1, "white-refresh", Color.WHITE)
    white.rested = True
    _activate_bs_then_cores_and_white(nauman, engine.state, Context(controller=p1, source=nauman))
    assert bs.rested is False and white.rested is False

    ragna = _put(engine, p1, AreaType.TRASH, CARD_REGISTRY["white_09_01_EX03_00"])
    p1.field.clear()
    cheap = _put(
        engine,
        p1,
        AreaType.FIELD,
        Card("cheap-bs", "Cheap", "Cheap", CardType.F_MINION, race_jp="BS", cost={Color.WHITE: 2}),
        rested=True,
    )
    _activate_cheap_bs(ragna, engine.state, Context(controller=p1, source=ragna))
    assert cheap.rested is False

    destroyed = _put(
        engine,
        p1,
        AreaType.TRASH,
        Card("cost2", "Cost2", "Cost2", CardType.F_MINION, cost={Color.YELLOW: 2}),
    )
    off_field = Context(
        controller=p1,
        source=destroyed,
        target=destroyed,
        destroyed_group=(destroyed,),
        effect_source_area=AreaType.FIELD,
    )
    assert _own_cost_two_destroyed(destroyed, engine.state, off_field) is True
    other = _put(engine, p1, AreaType.TRASH, Card("other2", "Other", "Other", CardType.F_MINION, cost={Color.YELLOW: 2}))
    assert _own_cost_two_destroyed(
        destroyed,
        engine.state,
        Context(controller=p1, target=other, destroyed_group=(other, destroyed), effect_source_area=AreaType.FIELD),
    ) is False

    look = next(effect for effect in CARD_REGISTRY["yellow_03_01_EX03_00"].effects if effect.timing is EffectTiming.ON_SUMMON)
    assert look.min_targets == 1 and look.optional is False

    sophia = _put(engine, p1, AreaType.FIELD, CARD_REGISTRY["yellow_05_01_EX03_00"])
    p1.deck.clear()
    kept = _put(engine, p1, AreaType.DECK, Card("not-two", "No", "No", CardType.F_MINION, cost={Color.YELLOW: 3}))
    shuffled = []
    engine.rng.shuffle = lambda seq: shuffled.append(True) or None
    _summon_cost_two_and_shuffle(sophia, engine.state, Context(controller=p1, source=sophia))
    assert shuffled == [True]
    assert kept in p1.deck and kept not in p1.field


def test_ex03_localization_rows_are_repaired():
    from pathlib import Path

    root = Path(r"D:\Zenonzard_game\work\ex03_hybrid_prod")
    ex03 = (root / "zz" / "ex03_data.tsv").read_text(encoding="utf-8")
    bilingual = (root / "data" / "cards_bilingual_v4.tsv").read_text(encoding="utf-8")
    zh = (root / "zz" / "web" / "translations" / "zz_card_pool_zh.tsv").read_text(encoding="utf-8")
    for text in (ex03, bilingual):
        assert "<Base> [When Retreating]" in text
        assert "colorless_03_01_EX03_00" in text and "<Base> [When Placed]" not in text.split("colorless_03_01_EX03_00", 1)[1].split("colorless_11", 1)[0]
        assert "《ベース》\\n【後退時】" in text
        assert "Cost Reduction: Red, White, Purple" in text
        assert "Cost Reduction: R, W," not in text
    assert "《Base》 【后退时】" in zh
    assert "［费用减免：红白紫］" in zh and "LEGEND" not in zh.split("colorless_11_01_EX03_00", 1)[1].split("green_00_00_EX03_00", 1)[0]
    assert zh.split("green_06_01_EX03_00", 1)[1].split("green_07_01_EX03_00", 1)[0].startswith("\t星骑士赫丘利Ω\t\"［飞来］")
    purple = zh.split("purple_10_01_EX03_00", 1)[1].split("red_06_01_EX03_00", 1)[0]
    assert "［费用减免：紫］" in purple and "Trash" in purple and "Tr\nash" not in purple
    assert "「骑士的霸王索迪亚斯·亚瑟」以外的" in purple and "除此卡以外的" not in purple
    assert zh.split("yellow_02_01_EX03_00", 1)[1].split("yellow_02_01_EX03_01", 1)[0].startswith("\t麒麟星兽琳\t\"［费用减免：黄］")
    cleo = zh.split("yellow_02_01_EX03_04", 1)[1].split("yellow_02_02_EX03_00", 1)[0]
    assert "EPIC" not in cleo
    helvim = zh.split("yellow_03_01_EX03_00", 1)[1].split("yellow_05_01_EX03_00", 1)[0]
    assert "将其中 1 张黄色 Magic 卡公开并加入手牌。将其余卡随机放回卡组底。" in helvim
    assert "将自己 Trash 中 1 张黄色 Magic 卡返回手牌。" in helvim


def test_ex03_auto_discovery_and_spec_metadata():
    import csv
    import json
    from pathlib import Path
    import zz.ex03 as ex03_mod

    root = Path(r"D:\Zenonzard_game\work\ex03_hybrid_prod")
    files = sorted(
        p.stem for p in (root / "zz" / "ex03_cards").glob("*.py")
        if p.name != "__init__.py" and not p.name.startswith("_")
    )
    assert list(ex03_mod.EX03_CARD_IDS) == files
    assert ex03_mod._MODULES == tuple((cid, f"zz.ex03_cards.{cid}") for cid in files)
    with (root / "zz" / "ex03_data.tsv").open(encoding="utf-8-sig", newline="") as handle:
        ex03_rows = {r["image_id"]: r for r in csv.DictReader(handle, delimiter="\t")}
    assert len(ex03_rows) == 61
    spec = json.loads((root / "docs" / "ex03_23_remaining_spec.json").read_text(encoding="utf-8"))
    assert spec["total_cards"] == 23
    assert len(spec["cards"]) == 23


def test_ex03_lowest_cost_filter_and_force_protection_guard():
    session, p1, p2 = _new_session(4301)
    engine = session.engine
    p2.field.clear()
    src = _put(engine, p1, AreaType.HAND, Card("spell", "Spell", "Spell", CardType.MAGIC, printed_color=Color.BLUE))

    def protect_destroy(protector, target, operation, _state):
        return protector is target and operation == "destroy"

    protected0 = _put(engine, p2, AreaType.FIELD, Card("e0", "E0", "E0", CardType.F_MINION, cost={}, bp=200, effect_protection=protect_destroy))
    low1a = _put(engine, p2, AreaType.FIELD, Card("e1a", "E1a", "E1a", CardType.F_MINION, cost={Color.BLUE: 1}, bp=200))
    low1b = _put(engine, p2, AreaType.FIELD, Card("e1b", "E1b", "E1b", CardType.F_MINION, cost={Color.COLORLESS: 1}, bp=200))
    high3 = _put(engine, p2, AreaType.FIELD, Card("e3", "E3", "E3", CardType.F_MINION, cost={Color.BLUE: 3}, bp=400))

    lowest_effect = EffectSpec(
        EffectTiming.ON_CAST_MAGIC,
        lambda *_a: None,
        target_kind="enemy_minion",
        params={"lowest_cost": True, "protection_operation": "destroy"},
    )
    eligible = session._eligible_targets(p1, "enemy_minion", None, lowest_effect, source_ci=src)
    assert eligible == [low1a, low1b]
    assert protected0 not in eligible and high3 not in eligible
    matcher = effect_target_filter(engine, lowest_effect, source=src)
    assert matcher(low1a) and matcher(low1b) and not matcher(protected0) and not matcher(high3)
    assert engine.is_protected_from_card_effect(p2.forces[0], source=src, operation="rest") is False


def test_ex03_brave_granted_keywords_and_blessing_turn_flag_cleanup():
    session, p1, p2 = _new_session(4302)
    engine = session.engine
    row = {
        "image_id": "test_brave_wolf",
        "boost_bp": "+200",
        "boost_dp": "+1",
    }
    brave_card = Card(
        id="test_brave_wolf",
        name_jp="Brave Wolf",
        name_en="Brave Wolf",
        type=CardType.B_MINION,
        printed_color=Color.GREEN,
        mana_color=Color.GREEN,
        keywords=[Keyword.KAGO, Keyword.PENETRATE],
        effects=[
            EffectSpec(
                EffectTiming.CONTINUOUS,
                lambda *_a: None,
                params={"granted_by_blessing": True, "grants_keywords": (Keyword.PENETRATE,)},
                active_areas=(AreaType.BLESSING,),
            )
        ],
    )
    configure_brave_card(
        brave_card,
        row,
        bless_condition=bless_bs_min_cost(4),
        granted_keywords=(Keyword.PENETRATE,),
    )
    assert brave_card.race_jp == BRAVE_RACE
    assert brave_card.boost_bp == 200 and brave_card.boost_dp == 1
    assert Keyword.KAGO in brave_card.keywords and Keyword.PENETRATE not in brave_card.keywords

    host = _put(
        engine,
        p1,
        AreaType.FIELD,
        Card("bs4", "BS4", "BS4", CardType.F_MINION, cost={Color.GREEN: 4}, race_jp=BS_RACE, bp=400),
    )
    small_bs = _put(
        engine,
        p1,
        AreaType.FIELD,
        Card("bs2", "BS2", "BS2", CardType.F_MINION, cost={Color.GREEN: 2}, race_jp=BS_RACE, bp=200),
    )
    mana = _put(engine, p1, AreaType.BASE, brave_card)
    assert brave_card.bless_condition(mana, host, engine.state) is True
    assert brave_card.bless_condition(mana, small_bs, engine.state) is False

    p1.base.remove(mana)
    mana.area = AreaType.BLESSING
    mana.flags.add("turn:ex03_test_blessing_once")
    host.blessings.append(mana)
    assert Keyword.PENETRATE in engine.effective_keywords(host)
    assert any(
        eff["kind"] == "blessing_keywords" and "PENETRATE" in eff["keywords"]
        for eff in engine.card_active_effects(host)
    )

    for i in range(6):
        _put(engine, p1, AreaType.DECK, Card(f"d1_{i}", f"D1_{i}", f"D1_{i}", CardType.F_MINION))
        _put(engine, p2, AreaType.DECK, Card(f"d2_{i}", f"D2_{i}", f"D2_{i}", CardType.F_MINION))
    engine.end_turn()
    engine.continue_end_turn()
    assert "turn:ex03_test_blessing_once" not in mana.flags


def test_ex03_turn_refresh_minion_buff_for_golem_or_giant():
    session, p1, p2 = _new_session(4303)
    engine = session.engine
    p1.field.clear()
    src = _put(engine, p1, AreaType.BASE, Card("gw", "GW", "GW", CardType.B_MINION, printed_color=Color.BLUE, mana_color=Color.BLUE))
    golem = _put(engine, p1, AreaType.FIELD, Card("g", "G", "G", CardType.F_MINION, race_jp=f"{BS_RACE}|{GOLEM_RACE}", bp=300, dp=1), rested=True)
    giant = _put(engine, p1, AreaType.FIELD, Card("gi", "Gi", "Gi", CardType.F_MINION, race_jp=f"{BS_RACE}|{GIANT_RACE}", bp=400, dp=1), rested=False)
    bs_only = _put(engine, p1, AreaType.FIELD, Card("bs", "BS", "BS", CardType.F_MINION, race_jp=BS_RACE, bp=300, dp=1), rested=True)

    engine.grant_turn_refresh_minion_buff(p1, races_any=(GOLEM_RACE, GIANT_RACE), bp_delta=100, dp_delta=1, source=src)
    assert any(e["kind"] == "golem_giant_refresh_buff" for e in engine.player_active_effects(p1))

    # Moving source away must not cancel the granted player effect.
    p1.base.remove(src)
    src.area = AreaType.TRASH
    p1.trash.append(src)

    assert engine.refresh_target(golem) is True
    assert engine.effective_bp(golem) == 400 and engine.effective_dp(golem) == 2
    assert engine.refresh_target(giant) is False  # Already active
    assert engine.effective_bp(giant) == 400 and engine.effective_dp(giant) == 1
    assert engine.refresh_target(bs_only) is True
    assert engine.effective_bp(bs_only) == 300 and engine.effective_dp(bs_only) == 1

    # Turn ends -> buff on Golem remains permanent, future refreshes no longer buff.
    for i in range(4):
        _put(engine, p2, AreaType.DECK, Card(f"d2_{i}", f"D2_{i}", f"D2_{i}", CardType.F_MINION))
    engine.end_turn()
    engine.continue_end_turn()
    assert not any(e["kind"] == "golem_giant_refresh_buff" for e in engine.player_active_effects(p1))
    assert engine.effective_bp(golem) == 400 and engine.effective_dp(golem) == 2
    giant.rested = True
    assert engine.refresh_target(giant) is True
    assert engine.effective_bp(giant) == 400 and engine.effective_dp(giant) == 1


def test_ex03_next_opponent_turn_damage_core_and_full_base_replacement():
    session, p1, p2 = _new_session(4304)
    engine = session.engine
    p1.base.clear()
    for idx in range(10):
        _put(engine, p1, AreaType.BASE, Card(f"m{idx}", f"M{idx}", f"M{idx}", CardType.MANA_TOKEN))
    momose = _put(engine, p1, AreaType.TRASH, Card("momose", "Momose", "Momose", CardType.B_MINION, mana_color=Color.GREEN))

    engine.grant_next_opponent_turn_damage_place_core(p1, source=momose, amount=1, rested=False)
    assert not any(e["kind"] == "damage_place_core" for e in engine.player_active_effects(p1))

    # Own turn damage does NOT trigger yet.
    for i in range(4):
        _put(engine, p1, AreaType.DECK, Card(f"d1_{i}", f"D1_{i}", f"D1_{i}", CardType.F_MINION))
        _put(engine, p2, AreaType.DECK, Card(f"d2_{i}", f"D2_{i}", f"D2_{i}", CardType.F_MINION))
    opp_attacker = _put(engine, p2, AreaType.FIELD, Card("opp_att", "OppAtt", "OppAtt", CardType.F_MINION, bp=300, dp=1))
    engine._damage_player(p1, 1, source=opp_attacker, damage_kind="minion_dp")
    assert not any(c.card.id == CORE_ID for c in p1.base)

    # Advance to P2's turn (opponent's next turn).
    engine.end_turn()
    engine.continue_end_turn()
    engine.continue_standby()
    assert engine.state.active is p2
    assert any(e["kind"] == "damage_place_core" for e in engine.player_active_effects(p1))

    # Player Life damage while the trigger is active places a Core (ZZ-10).
    p1.base.pop()
    life_before = p1.life
    engine._damage_player(p1, 1, source=opp_attacker, damage_kind="minion_dp")
    assert p1.life == life_before - 1
    life_cores = [c for c in p1.base if c.card.id == CORE_ID]
    assert len(life_cores) == 1 and life_cores[0].rested is False and len(p1.base) == 10

    # Force damage triggers replacement prompt when p1.base is full (10/10), then places active Core.
    sac = p1.base[0]
    engine._damage_force(p1.forces[0], 1, source=opp_attacker, damage_kind="minion_dp")
    assert session.prompt["kind"] == "effect_target"
    assert session.prompt["choiceKind"] == "ally_base"
    sac_opt = next(opt for opt in session.prompt["options"] if opt.get("cardIid") == sac.iid)
    session.choose(session.prompt["id"], sac_opt["id"])
    cores = [c for c in p1.base if c.card.id == CORE_ID]
    assert len(cores) == 2 and all(core.rested is False for core in cores) and sac not in p1.base

    # End P2's turn -> effect expires.
    engine.end_turn()
    engine.continue_end_turn()
    engine.continue_standby()
    assert not any(e["kind"] == "damage_place_core" for e in engine.player_active_effects(p1))
    before_cores = len([c for c in p1.base if c.card.id == CORE_ID])
    engine._damage_player(p1, 1, source=opp_attacker, damage_kind="minion_dp")
    assert len([c for c in p1.base if c.card.id == CORE_ID]) == before_cores


def test_ex03_wig_bind_turn_locks_and_helpers():
    session, p1, p2 = _new_session(4305)
    engine = session.engine
    p1.field.clear()
    p2.field.clear()
    attacker = _put(engine, p1, AreaType.FIELD, Card("att", "Att", "Att", CardType.F_MINION, printed_color=Color.YELLOW, bp=300, dp=1), rested=False)
    e_red = _put(engine, p2, AreaType.FIELD, Card("ered", "ERed", "ERed", CardType.F_MINION, printed_color=Color.RED, bp=300, dp=1), rested=False)
    e_neutral = _put(engine, p2, AreaType.FIELD, Card("eneu", "ENeu", "ENeu", CardType.F_MINION, printed_color=Color.COLORLESS, bp=300, dp=1), rested=False)
    y_magic = _put(engine, p2, AreaType.HAND, Card("ym", "YM", "YM", CardType.MAGIC, printed_color=Color.YELLOW, cost={}, flash_timing_ok=True))
    b_magic = _put(engine, p2, AreaType.HAND, Card("bm", "BM", "BM", CardType.MAGIC, printed_color=Color.BLUE, cost={}, flash_timing_ok=True))

    engine.apply_turn_colored_minion_action_lock(p2)
    engine.apply_turn_magic_color_restriction(p2, {Color.YELLOW})
    e_late_green = _put(engine, p2, AreaType.FIELD, Card("elate", "ELate", "ELate", CardType.F_MINION, printed_color=Color.GREEN, bp=300, dp=1), rested=False)

    blockers = engine.legal_blockers(attacker)
    assert e_neutral in blockers and e_red not in blockers and e_late_green not in blockers
    assert any(e["kind"] == "cannot_attack_and_block" for e in engine.card_active_effects(e_red))
    assert not any(e["kind"] == "cannot_attack_and_block" for e in engine.card_active_effects(e_neutral))
    assert engine.can_use_card(p2, y_magic) is True
    assert engine.can_use_card(p2, b_magic) is False
    player_kinds = {e["kind"] for e in engine.player_active_effects(p2)}
    assert {"colored_minions_cannot_attack_or_block", "magic_only_yellow"}.issubset(player_kinds)

    # Switch to P2's turn -> lock expires; also test new colored-minion lock directly on active turn.
    for i in range(4):
        _put(engine, p2, AreaType.DECK, Card(f"d2_{i}", f"D2_{i}", f"D2_{i}", CardType.F_MINION))
    engine.end_turn()
    engine.continue_end_turn()
    engine.continue_standby()
    engine._set_step(Step.MAIN)
    assert engine.can_use_card(p2, b_magic) is True
    assert engine.can_attack(e_red) is True
    engine.apply_turn_colored_minion_action_lock(p2)
    assert engine.can_attack(e_red) is False
    assert engine.can_attack(e_neutral) is True

    # Test new helpers in zz.ex03_helpers:
    p1.hand.clear()
    p2.hand.clear()
    src = _put(engine, p1, AreaType.BASE, Card("src", "Src", "Src", CardType.B_MINION, mana_color=Color.YELLOW))
    for i in range(4):
        _put(engine, p2, AreaType.HAND, Card(f"oh{i}", f"OH{i}", f"OH{i}", CardType.F_MINION))
    assert discard_all_hand_and_draw_to_opponent(src, engine.state) == 0  # 0 discarded -> draws 0

    for i in range(2):
        _put(engine, p1, AreaType.HAND, Card(f"mh{i}", f"MH{i}", f"MH{i}", CardType.F_MINION))
    p1.deck.clear()
    top_cards = [
        _put(engine, p1, AreaType.DECK, Card(f"d{i}", f"D{i}", f"D{i}", CardType.F_MINION, printed_color=Color.YELLOW if i < 2 else Color.BLUE, cost={Color.YELLOW if i < 2 else Color.BLUE: 2}))
        for i in range(6)
    ]
    assert discard_all_hand_and_draw_to_opponent(src, engine.state) == 4
    assert len(p1.hand) == 4

    p1.deck.clear()
    engine.set_policies(_FirstTargetPolicy(), _FirstTargetPolicy())
    y2_a = _put(engine, p1, AreaType.DECK, Card("y2a", "Y2a", "Y2a", CardType.F_MINION, printed_color=Color.YELLOW, cost={Color.YELLOW: 2}))
    b2 = _put(engine, p1, AreaType.DECK, Card("b2", "B2", "B2", CardType.MAGIC, printed_color=Color.BLUE, cost={Color.BLUE: 2}))
    y2_b = _put(engine, p1, AreaType.DECK, Card("y2b", "Y2b", "Y2b", CardType.MAGIC, printed_color=Color.YELLOW, cost={Color.YELLOW: 1, Color.COLORLESS: 1}))
    bottom = _put(engine, p1, AreaType.DECK, Card("bot", "Bot", "Bot", CardType.F_MINION))
    added = look_top_n_add_all_matching(
        src,
        engine.state,
        top_n=3,
        predicate=lambda c: sum(c.card.cost.values()) == 2 and engine._card_color(c.card) is Color.YELLOW,
    )
    assert added == [y2_a, y2_b] and y2_a in p1.hand and y2_b in p1.hand
    assert p1.deck == [bottom, b2]

    # activate_matching_own_minions & mill_own_top & summon_matching_from_trash & top7_card look window
    m_c2 = _put(engine, p1, AreaType.FIELD, Card("mc2", "MC2", "MC2", CardType.F_MINION, cost={Color.YELLOW: 2}), rested=True)
    m_c3 = _put(engine, p1, AreaType.FIELD, Card("mc3", "MC3", "MC3", CardType.F_MINION, cost={Color.YELLOW: 3}), rested=True)
    assert activate_matching_own_minions(src, engine.state, lambda c: sum(c.card.cost.values()) == 2) == [m_c2]
    assert m_c2.rested is False and m_c3.rested is True

    engine.set_policies(_FirstTargetPolicy(), _FirstTargetPolicy())
    t1 = _put(engine, p1, AreaType.TRASH, Card("t1", "T1", "T1", CardType.F_MINION, printed_color=Color.YELLOW, cost={Color.YELLOW: 2}))
    t2 = _put(engine, p1, AreaType.TRASH, Card("t2", "T2", "T2", CardType.F_MINION, printed_color=Color.COLORLESS, cost={Color.COLORLESS: 2}))
    summoned = summon_matching_from_trash(src, engine.state, min_n=3, max_n=3, predicate=lambda c: sum(c.card.cost.values()) == 2)
    assert summoned == [t1, t2] and t1 in p1.field and t2 in p1.field

    p1.deck.clear()
    for i in range(8):
        _put(engine, p1, AreaType.DECK, Card(f"top{i}", f"Top{i}", f"Top{i}", CardType.F_MINION, race_jp=ZODIAC_DEITY_RACE if i == 6 else ""))
    assert len(session._revealed_cards_for_effect(p1, "top7_card")) == 7
    assert len(session._eligible_targets(p1, "top7_card")) == 7
    assert len(mill_own_top(src, engine.state, 5)) == 5


def test_ex03_pilots_and_level_evolution_chain():
    import zz.ex03 as ex03_mod
    from zz.pc03 import expand_pc03_evolution_pairs

    session, p1, p2 = _new_session(4306, card_id="blue_00_00_EX03_00", zone="hand")
    engine = session.engine

    hideto_lv1 = CARD_REGISTRY["blue_00_00_EX03_00"]
    assert hideto_lv1.cannot_move is True
    assert hideto_lv1.type is CardType.B_MINION
    assert "CARD_BATTLER" not in hideto_lv1.race_jp and CARD_BATTLER_RACE in hideto_lv1.race_jp

    wig_bind = CARD_REGISTRY["yellow_08_02_EX03_00"]
    assert wig_bind.type is CardType.MAGIC
    assert wig_bind.cost == {Color.YELLOW: 4, Color.COLORLESS: 4}
    assert wig_bind.flash_timing_ok is True and wig_bind.main_timing_ok is False
    assert "other than Yellow" in wig_bind.ability_en

    # Verify full evolution upgrade when Lv2 target is registered (restored cleanly afterward).
    synthetic_lv2 = Card(
        id="blue_00_00_EX03_01",
        name_jp="硯 秀斗 Lv2",
        name_en="Hideto Suzuri Lv.2",
        type=CardType.B_MINION,
        printed_color=Color.BLUE,
        mana_color=Color.BLUE,
        race_jp=CARD_BATTLER_RACE,
        cannot_move=True,
    )
    previous_lv2 = CARD_REGISTRY.get("blue_00_00_EX03_01")
    CARD_REGISTRY["blue_00_00_EX03_01"] = synthetic_lv2
    try:
        hand_copy = _put(engine, p1, AreaType.HAND, hideto_lv1)
        deck_copy = _put(engine, p1, AreaType.DECK, hideto_lv1)
        placed = p1.hand[0]
        p1.hand.remove(placed)
        placed.area = AreaType.BASE
        p1.base.append(placed)
        ctx = Context(controller=p1, source=placed)
        on_place = next(e for e in hideto_lv1.effects if e.timing is EffectTiming.ON_PLACE_BASE)
        assert on_place.condition(placed, engine.state, ctx) is True
        on_place.fn(placed, engine.state, ctx)
        assert any(c.card.id == "blue_00_01_EX03_00" for c in p1.hand)
        assert placed.card is synthetic_lv2
        assert hand_copy.card is synthetic_lv2
        assert deck_copy.card is synthetic_lv2
        assert engine.pc03_current_card_id(p1, "blue_00_00_EX03_00") == "blue_00_00_EX03_01"
        assert ex03_mod.validate_ex03_completeness() == ["blue_00_00_EX03_01"]
        synthetic_lv2.deck_buildable = False
        assert ex03_mod.validate_ex03_completeness() == []
        expanded = expand_pc03_evolution_pairs({"blue_00_00_EX03_00": "blue_00_00_EX03_01"})
        assert expanded == {"blue_00_00_EX03_00": "blue_00_00_EX03_01"}
    finally:
        if previous_lv2 is None:
            CARD_REGISTRY.pop("blue_00_00_EX03_01", None)
        else:
            CARD_REGISTRY["blue_00_00_EX03_01"] = previous_lv2


def test_ex03_summoner_outside_cards_are_not_deck_buildable():
    from pathlib import Path
    import pytest
    import zz.ex03 as ex03_mod
    from zz.decks import is_user_deck_card_id, validate_recipe, validate_user_deck_recipe
    from zz.web.assets import AssetIndex
    from zz.web.catalog import catalog_dto

    expected_non_buildable = {
        # Lv2 / Lv3 Card Battlers
        "blue_00_00_EX03_01",
        "blue_00_00_EX03_02",
        "green_00_00_EX03_01",
        "green_00_00_EX03_02",
        "yellow_00_00_EX03_01",
        "yellow_00_00_EX03_02",
        # Outside-only cards added by Card Battlers
        "blue_00_01_EX03_00",
        "blue_06_01_EX03_00",
        "blue_08_01_EX03_01",
        "green_01_01_EX03_01",
        "green_07_01_EX03_00",
        "green_04_02_EX03_01",
        "yellow_02_01_EX03_04",
        "yellow_05_01_EX03_00",
        "yellow_07_01_EX03_02",
    }
    assert ex03_mod.validate_ex03_completeness() == []
    catalog_by_id = {row["id"]: row for row in catalog_dto(AssetIndex(Path(".").resolve()))["cards"]}

    for card_id in ex03_mod.EX03_CARD_IDS:
        expected_buildable = card_id not in expected_non_buildable
        assert CARD_REGISTRY[card_id].deck_buildable is expected_buildable, card_id
        assert is_user_deck_card_id(card_id) is expected_buildable, card_id
        assert catalog_by_id[card_id]["deckBuildable"] is expected_buildable, card_id

    for card_id in ("yellow_02_01_EX03_04", "blue_00_01_EX03_00", "green_04_02_EX03_01"):
        with pytest.raises(ValueError):
            validate_recipe({card_id: 1, "yellow_00_01_00_00": 39})
        with pytest.raises(ValueError):
            validate_user_deck_recipe({card_id: 1, "yellow_00_01_00_00": 39})


def test_magisa_shows_private_top3_look_window_and_announces_once():
    from zz.multiplayer.views import build_player_view

    # Case 1: With convertible mana and 2 matching cost-2 Yellow cards in top 3.
    session, p1, _p2 = _new_session(4401, card_id="yellow_00_00_EX03_03", zone="hand")
    engine = session.engine
    magisa = _put(engine, p1, AreaType.HAND, CARD_REGISTRY["yellow_00_00_EX03_03"])
    token = _put(engine, p1, AreaType.BASE, Card("t", "無色マナ", "Mana", CardType.MANA_TOKEN))
    p1.deck.clear()
    y_magic = _put(engine, p1, AreaType.DECK, CARD_REGISTRY["yellow_02_03_01_00"])
    b_card = _put(engine, p1, AreaType.DECK, CARD_REGISTRY["blue_02_02_00_01"])
    y_minion = _put(engine, p1, AreaType.DECK, CARD_REGISTRY["yellow_02_02_00_01"])
    fourth = _put(engine, p1, AreaType.DECK, CARD_REGISTRY["yellow_02_01_04_01"])
    engine.state.step = Step.MANA
    session._prompt_main_action()

    place_opt = next(
        opt for opt in session.prompt["options"]
        if opt.get("kind") == "play_to_base" and opt.get("cardIid", opt.get("iid")) == magisa.iid
    )
    res1 = session.choose(session.prompt["id"], place_opt["id"])
    assert res1["error"] is None
    assert session.prompt["choiceKind"] == "ally_colorless_nonminion_mana"
    assert len([ev for ev in res1["animationEvents"] if ev["type"] == "effect"]) == 1

    mana_opt = next(opt for opt in session.prompt["options"] if opt.get("cardIid") == token.iid)
    res2 = session.choose(session.prompt["id"], mana_opt["id"])
    assert res2["error"] is None
    assert token.card.id == CORE_ID
    # Second clause shares announcement_group: no duplicate banner.
    assert [ev for ev in res2["animationEvents"] if ev["type"] == "effect"] == []
    assert res2["publicReveals"] == []

    prompt = session.prompt
    assert prompt["kind"] == "effect_target" and prompt["choiceKind"] == "top3_card"
    assert [c["cardIid"] for c in prompt["revealedCards"]] == [y_magic.iid, b_card.iid, y_minion.iid]
    assert [o["cardIid"] for o in prompt["options"] if o.get("cardIid")] == [y_magic.iid, y_minion.iid]
    assert prompt["requiredTargetCount"] == 2 and prompt["minimumTargetCount"] == 2
    opp_view = build_player_view(session, player_id="player_2", revision=2, state_hash="magisa-private")
    assert opp_view["prompt"] is None

    selected_ids = [o["id"] for o in prompt["options"] if o.get("cardIid") in {y_magic.iid, y_minion.iid}]
    res3 = session.choose(prompt["id"], selected_ids[0], {"selectedOptionIds": selected_ids})
    assert res3["error"] is None
    assert {r["card"]["iid"] for r in res3["publicReveals"]} == {y_magic.iid, y_minion.iid}
    assert y_magic in p1.hand and y_minion in p1.hand
    assert b_card not in p1.hand and p1.deck == [fourth, b_card]

    # Case 2: 0 matching cards and no convertible mana -> still opens private top3 look window with skip.
    session2, p1_2, _ = _new_session(4402, card_id="yellow_00_00_EX03_03", zone="hand")
    eng2 = session2.engine
    magisa2 = _put(eng2, p1_2, AreaType.HAND, CARD_REGISTRY["yellow_00_00_EX03_03"])
    p1_2.deck.clear()
    d1 = _put(eng2, p1_2, AreaType.DECK, CARD_REGISTRY["blue_02_02_00_01"])
    d2 = _put(eng2, p1_2, AreaType.DECK, CARD_REGISTRY["red_00_01_00_00"])
    d3 = _put(eng2, p1_2, AreaType.DECK, CARD_REGISTRY["yellow_03_01_EX03_00"])
    d4 = _put(eng2, p1_2, AreaType.DECK, CARD_REGISTRY["yellow_02_03_01_00"])
    eng2.state.step = Step.MANA
    session2._prompt_main_action()

    place_opt2 = next(
        opt for opt in session2.prompt["options"]
        if opt.get("kind") == "play_to_base" and opt.get("cardIid", opt.get("iid")) == magisa2.iid
    )
    res_nomatch = session2.choose(session2.prompt["id"], place_opt2["id"])
    assert res_nomatch["error"] is None
    assert len([ev for ev in res_nomatch["animationEvents"] if ev["type"] == "effect"]) == 1
    assert session2.prompt["choiceKind"] == "top3_card"
    assert [c["cardIid"] for c in session2.prompt["revealedCards"]] == [d1.iid, d2.iid, d3.iid]
    assert [o["kind"] for o in session2.prompt["options"]] == ["effect_target_skip"]
    assert res_nomatch["publicReveals"] == []

    skip_opt = session2.prompt["options"][0]
    res_done = session2.choose(session2.prompt["id"], skip_opt["id"])
    assert res_done["error"] is None
    assert res_done["publicReveals"] == []
    assert p1_2.deck[0] is d4 and set(p1_2.deck[1:]) == {d1, d2, d3}


def test_minogamen_top1_filter_contract_and_kleio_self_destroy():
    session, p1, _ = _new_session(4403, card_id="yellow_02_01_EX03_02", zone="hand")
    engine = session.engine
    mino = _put(engine, p1, AreaType.HAND, CARD_REGISTRY["yellow_02_01_EX03_02"])
    _put(engine, p1, AreaType.BASE, CARD_REGISTRY["yellow_00_01_00_00"])
    _put(engine, p1, AreaType.BASE, CARD_REGISTRY["yellow_00_01_00_00"])
    p1.deck.clear()
    top_nonmatch = _put(engine, p1, AreaType.DECK, CARD_REGISTRY["colorless_03_02_00_00"])
    second = _put(engine, p1, AreaType.DECK, CARD_REGISTRY["red_00_01_00_00"])
    session._prompt_main_action()

    play_opt = next(
        opt for opt in session.prompt["options"]
        if opt.get("kind") == "play_card" and opt.get("cardIid", opt.get("iid")) == mino.iid
    )
    res = session.choose(session.prompt["id"], play_opt["id"])
    assert res["error"] is None
    assert session.prompt["choiceKind"] == "top1_card"
    assert [c["cardIid"] for c in session.prompt["revealedCards"]] == [top_nonmatch.iid]
    assert [o["kind"] for o in session.prompt["options"]] == ["effect_target_skip"]

    res2 = session.choose(session.prompt["id"], session.prompt["options"][0]["id"])
    assert res2["error"] is None
    assert res2["publicReveals"] == []
    assert p1.deck == [second, top_nonmatch]

    # Kleio (cost-2 own minion) draws 1 when destroyed itself, matching Kikasaal.
    session._clear_prompt()
    kleio = _put(engine, p1, AreaType.FIELD, CARD_REGISTRY["yellow_02_01_EX03_04"])
    hand_before = len(p1.hand)
    engine.destroy_target(kleio, source=kleio)
    engine.triggers.resolve_all()
    assert kleio in p1.trash
    assert len(p1.hand) == hand_before + 1


def test_maparrot_placing_magisa_prompts_interactively_and_naumannguard_draws_before_base_replace():
    # Maparrot placing Magisa from hand triggers Magisa's deferred GameSession prompts cleanly.
    session, p1, _ = _new_session(4404, card_id="green_02_01_EX03_00", zone="hand")
    engine = session.engine
    maparrot = _put(engine, p1, AreaType.HAND, CARD_REGISTRY["green_02_01_EX03_00"])
    magisa = _put(engine, p1, AreaType.HAND, CARD_REGISTRY["yellow_00_00_EX03_03"])
    _put(engine, p1, AreaType.BASE, CARD_REGISTRY["green_00_01_00_00"])
    _put(engine, p1, AreaType.BASE, CARD_REGISTRY["green_00_01_00_00"])
    token = _put(engine, p1, AreaType.BASE, Card("t", "無色マナ", "Mana", CardType.MANA_TOKEN))
    p1.deck.clear()
    y_cost2 = _put(engine, p1, AreaType.DECK, CARD_REGISTRY["yellow_02_03_01_00"])
    other1 = _put(engine, p1, AreaType.DECK, CARD_REGISTRY["blue_02_02_00_01"])
    other2 = _put(engine, p1, AreaType.DECK, CARD_REGISTRY["red_00_01_00_00"])
    session._prompt_main_action()

    play_opt = next(
        opt for opt in session.prompt["options"]
        if opt.get("kind") == "play_card" and opt.get("cardIid", opt.get("iid")) == maparrot.iid
    )
    assert session.choose(session.prompt["id"], play_opt["id"])["error"] is None
    assert session.prompt["choiceKind"] == "hand_base_minion"
    magisa_opt = next(opt for opt in session.prompt["options"] if opt.get("cardIid") == magisa.iid)
    assert session.choose(session.prompt["id"], magisa_opt["id"])["error"] is None

    assert magisa in p1.base and magisa.rested is True
    assert session.prompt["choiceKind"] == "ally_colorless_nonminion_mana"
    token_opt = next(opt for opt in session.prompt["options"] if opt.get("cardIid") == token.iid)
    assert session.choose(session.prompt["id"], token_opt["id"])["error"] is None

    assert session.prompt["choiceKind"] == "top3_card"
    assert [c["cardIid"] for c in session.prompt["revealedCards"]] == [y_cost2.iid, other1.iid, other2.iid]
    pick_opt = next(opt for opt in session.prompt["options"] if opt.get("cardIid") == y_cost2.iid)
    assert session.choose(session.prompt["id"], pick_opt["id"])["error"] is None
    assert y_cost2 in p1.hand

    # Naumannguard draws 3 BEFORE prompting for Base replacement at 10 Mana.
    session2, p1_2, p2_2 = _new_session(4405, card_id="white_08_01_EX03_00", zone="field")
    eng2 = session2.engine
    naumann = _put(eng2, p1_2, AreaType.FIELD, CARD_REGISTRY["white_08_01_EX03_00"])
    for i in range(10):
        _put(eng2, p1_2, AreaType.BASE, CARD_REGISTRY["white_00_01_00_00"])
    p1_2.deck.clear()
    drawn_cards = [_put(eng2, p1_2, AreaType.DECK, CARD_REGISTRY["blue_00_01_00_00"]) for _ in range(3)]
    killer = _put(eng2, p2_2, AreaType.FIELD, CARD_REGISTRY["red_00_01_00_00"])
    eng2.destroy_target(naumann, source=killer)
    eng2.triggers.resolve_all()

    assert all(card in p1_2.hand for card in drawn_cards)
    assert session2.prompt is not None and session2.prompt["choiceKind"] == "ally_base"
    assert session2.prompt["requiredTargetCount"] == 3
    replace_ids = [opt["id"] for opt in session2.prompt["options"][:3]]
    assert session2.choose(session2.prompt["id"], replace_ids[0], {"selectedOptionIds": replace_ids})["error"] is None
    assert len(p1_2.base) == 10
    assert sum(1 for m in p1_2.base if m.card.id == CORE_ID) == 3


def test_place_cores_to_base_requires_explicit_replacement_and_hououga_checks_destruction():
    import pytest

    class _EmptyTargetPolicy:
        def choose_target(self, _engine, _kind, _min_n, _max_n, _eligible):
            return []

    session, p1, _ = _new_session(4406)
    engine = session.engine
    engine.set_policies(_EmptyTargetPolicy(), _EmptyTargetPolicy())
    src = _put(engine, p1, AreaType.FIELD, CARD_REGISTRY["white_08_01_EX03_00"])
    for _ in range(10):
        _put(engine, p1, AreaType.BASE, CARD_REGISTRY["white_00_01_00_00"])
    with pytest.raises(IllegalActionError):
        place_cores_to_base(src, engine.state, 1, rested=True)

    hououga_card = CARD_REGISTRY["green_10_01_EX03_00"]
    atk_eff = next(e for e in hououga_card.effects if e.timing is EffectTiming.ON_ATTACK)
    assert atk_eff.params.get("protection_operation") == "destroy"
    engine.set_policies(_FirstTargetPolicy(), _FirstTargetPolicy())
    hououga = _put(engine, p1, AreaType.FIELD, hououga_card, rested=True)
    core_ci = _put(engine, p1, AreaType.BASE, CARD_REGISTRY[CORE_ID])
    original_destroy = engine.destroy_target
    engine.destroy_target = lambda *_args, **_kwargs: None
    try:
        atk_eff.fn(hououga, engine.state, Context(controller=p1, source=hououga))
    finally:
        engine.destroy_target = original_destroy
    assert core_ci in p1.base
    assert hououga.rested is True


def test_hououga_destroying_core_vanishes_without_trash_and_emits_base_destroy_fx():
    session, p1, p2 = _new_session(4407, card_id="green_10_01_EX03_00", zone="field")
    engine = session.engine
    engine.state.turn = 3
    hououga = _put(engine, p1, AreaType.FIELD, CARD_REGISTRY["green_10_01_EX03_00"])
    hououga.summoning_sickness = False
    core_ci = _put(engine, p1, AreaType.BASE, CARD_REGISTRY[CORE_ID])
    session._prompt_main_action()

    atk_opt = next(
        opt for opt in session.prompt["options"]
        if opt.get("kind") == "attack"
        and opt.get("attacker_iid") == hououga.iid
    )
    res_atk = session.choose(session.prompt["id"], atk_opt["id"])
    assert res_atk["error"] is None
    assert session.prompt is not None and session.prompt["kind"] == "attack_target"
    target_opt = next(
        opt for opt in session.prompt["options"]
        if opt.get("kind") in {"force", "player"}
    )
    res_target = session.choose(session.prompt["id"], target_opt["id"])
    assert res_target["error"] is None
    assert session.prompt is not None and session.prompt["choiceKind"] == "ally_base"

    core_opt = next(opt for opt in session.prompt["options"] if opt.get("cardIid") == core_ci.iid)
    res_destroy = session.choose(session.prompt["id"], core_opt["id"])
    assert res_destroy["error"] is None
    assert core_ci not in p1.base
    assert core_ci not in p1.trash
    assert core_ci not in p1.removed
    assert core_ci.area is AreaType.REMOVED
    assert hououga.rested is False

    destroy_events = [
        ev for ev in res_destroy["animationEvents"]
        if ev.get("type") == "destroy" and (ev.get("card") or {}).get("iid") == core_ci.iid
    ]
    assert len(destroy_events) == 1
    assert destroy_events[0]["fromArea"] == "base"
    assert destroy_events[0]["cause"] == "effect"
    assert destroy_events[0]["card"]["cardId"] == CORE_ID
    assert (destroy_events[0].get("sourceCard") or {}).get("cardId") == "green_10_01_EX03_00"
    assert not any(
        ev.get("type") == "zone_move" and (ev.get("card") or {}).get("iid") == core_ci.iid
        for ev in res_destroy["animationEvents"]
    )

    # Full-Base replacement ejecting a Core also vanishes it instead of putting it in Trash.
    session2, p1_2, _ = _new_session(4408)
    eng2 = session2.engine
    replaced_core = _put(eng2, p1_2, AreaType.BASE, CARD_REGISTRY[CORE_ID])
    for _ in range(9):
        _put(eng2, p1_2, AreaType.BASE, CARD_REGISTRY["green_00_01_00_00"])
    eng2._eject_base_card(p1_2, replaced_core, reason="replace")
    assert replaced_core not in p1_2.base
    assert replaced_core not in p1_2.trash
    assert replaced_core not in p1_2.removed
    assert replaced_core.area is AreaType.REMOVED


