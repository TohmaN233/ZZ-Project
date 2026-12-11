from __future__ import annotations

import random

from zz.ai import PassOnlyPolicy
import zz.decks  # noqa: F401
from zz.cards import CARD_REGISTRY
from zz.effects import EffectSpec, EffectTiming
from zz.engine import Engine
from zz.enums import AreaType, AttackTargetKind, CardType, Color, Keyword, Side, Step
from zz.forces import ALL_FORCES
from zz.model import Action, AttackTarget, Card, CardInstance, Context, ForceInstance, GameState, Player
from zz.web.session import GameSession


def _make_engine(seed: int = 1234) -> tuple[Engine, Player, Player]:
    p1 = Player(name="P1", side=Side.P1, is_first_player=True)
    p2 = Player(name="P2", side=Side.P2)
    p1.forces = [ForceInstance(force=ALL_FORCES["force_sho"], owner=p1, life=1, rested=True)]
    p2.forces = [ForceInstance(force=ALL_FORCES["force_sho"], owner=p2, life=1, rested=True)]
    engine = Engine(GameState(players=[p1, p2]), rng=random.Random(seed))
    engine.set_policies(PassOnlyPolicy(), PassOnlyPolicy())
    engine.state.step = Step.MAIN
    return engine, p1, p2


def _make_card(
    card_id: str,
    *,
    card_type: CardType = CardType.F_MINION,
    color: Color = Color.COLORLESS,
    cost: dict[Color, int] | None = None,
    bp: int = 300,
    dp: int = 1,
    race_jp: str = "",
    keywords: set[Keyword] | None = None,
    flash_timing_ok: bool = False,
    cost_reduction_colors: frozenset[Color] | tuple[Color, ...] = (),
    bless_condition=None,
    ignore_bless_condition=None,
    effects: list[EffectSpec] | None = None,
    cost_lock=None,
) -> Card:
    return Card(
        id=card_id,
        name_jp=card_id,
        name_en=card_id,
        type=card_type,
        cost=dict(cost or {}),
        bp=bp,
        dp=dp,
        race_jp=race_jp,
        keywords=set(keywords or set()),
        flash_timing_ok=flash_timing_ok,
        mana_color=color,
        printed_color=color,
        cost_reduction_colors=cost_reduction_colors,
        bless_condition=bless_condition,
        ignore_bless_condition=ignore_bless_condition,
        effects=list(effects or []),
        cost_lock=cost_lock,
    )


def test_cost_reduction_colors_reduces_single_and_multicolor_costs() -> None:
    engine, p1, p2 = _make_engine()
    green_hand = CardInstance(
        card=_make_card(
            "test_green_6",
            color=Color.GREEN,
            cost={Color.GREEN: 2, Color.COLORLESS: 4},
            cost_reduction_colors=frozenset({Color.GREEN}),
        ),
        owner=p1,
        area=AreaType.HAND,
    )
    redblue_hand = CardInstance(
        card=_make_card(
            "test_red_8",
            color=Color.RED,
            cost={Color.COLORLESS: 8},
            cost_reduction_colors=frozenset({Color.RED, Color.BLUE}),
        ),
        owner=p1,
        area=AreaType.HAND,
    )
    p1.hand.extend([green_hand, redblue_hand])

    p1.field.append(CardInstance(card=_make_card("ally_green", color=Color.GREEN), owner=p1, area=AreaType.FIELD))
    p1.field.append(CardInstance(card=_make_card("ally_red", color=Color.RED), owner=p1, area=AreaType.FIELD))
    p1.field.append(CardInstance(card=_make_card("ally_blue", color=Color.BLUE), owner=p1, area=AreaType.FIELD))
    p1.field.append(
        CardInstance(
            card=_make_card("ally_white_magic", card_type=CardType.MAGIC, color=Color.GREEN),
            owner=p1,
            area=AreaType.FIELD,
        )
    )
    p2.field.append(CardInstance(card=_make_card("enemy_green", color=Color.GREEN), owner=p2, area=AreaType.FIELD))

    assert engine.effective_cost(p1, green_hand) == {Color.GREEN: 2, Color.COLORLESS: 3}
    assert engine.effective_cost(p1, redblue_hand) == {Color.COLORLESS: 6}

    # cost_reduction_counts_as_any_color counts for every color on own turn, not opponent turn.
    any_color_card = _make_card("ally_any_color", color=Color.YELLOW)
    any_color_card.effects.append(
        EffectSpec(EffectTiming.CONTINUOUS, lambda *_args: None, params={"cost_reduction_counts_as_any_color": True})
    )
    p1.field.append(CardInstance(card=any_color_card, owner=p1, area=AreaType.FIELD))
    assert engine.effective_cost(p1, green_hand) == {Color.GREEN: 2, Color.COLORLESS: 2}
    assert engine.effective_cost(p1, redblue_hand) == {Color.COLORLESS: 5}

    engine.state.active_idx = 1
    assert engine.effective_cost(p1, green_hand) == {Color.GREEN: 2, Color.COLORLESS: 3}
    assert engine.effective_cost(p1, redblue_hand) == {Color.COLORLESS: 6}

    # cost_lock blocks cost reductions cleanly via _apply_cost_aura.
    engine.state.active_idx = 0
    locked_green = CardInstance(
        card=_make_card(
            "locked_green",
            color=Color.GREEN,
            cost={Color.GREEN: 2, Color.COLORLESS: 4},
            cost_reduction_colors=frozenset({Color.GREEN}),
            cost_lock=lambda *_args: True,
        ),
        owner=p1,
        area=AreaType.HAND,
    )
    p1.hand.append(locked_green)
    assert engine.effective_cost(p1, locked_green) == {Color.GREEN: 2, Color.COLORLESS: 4}


def test_ignore_bless_condition_bypass_by_race_preserves_other_constraints() -> None:
    engine, p1, p2 = _make_engine()
    engine.state.turn = 3
    engine.state.active_idx = 0
    engine.state.step = Step.MAIN
    p1.movement_right_count = 1
    host = CardInstance(
        card=_make_card(
            "yellow_beast",
            color=Color.YELLOW,
            race_jp="BS|ビースト",
            keywords={Keyword.KAGO},
            ignore_bless_condition=lambda _target, mana, _state: "ブレイヴ" in mana.card.race_jp.split("|"),
        ),
        owner=p1,
        area=AreaType.FIELD,
    )
    p1.field.append(host)

    brave_mana = CardInstance(
        card=_make_card(
            "test_brave",
            card_type=CardType.B_MINION,
            color=Color.RED,
            race_jp="BS|ブレイヴ",
            keywords={Keyword.KAGO},
            bless_condition=lambda *_args: False,
        ),
        owner=p1,
        area=AreaType.BASE,
    )
    second_brave = CardInstance(
        card=_make_card(
            "test_brave_2",
            card_type=CardType.B_MINION,
            color=Color.BLUE,
            race_jp="BS|ブレイヴ",
            keywords={Keyword.KAGO},
            bless_condition=lambda *_args: False,
        ),
        owner=p1,
        area=AreaType.BASE,
    )
    non_brave_mana = CardInstance(
        card=_make_card(
            "test_non_brave",
            card_type=CardType.B_MINION,
            color=Color.RED,
            race_jp="BS|ドラゴン",
            keywords={Keyword.KAGO},
            bless_condition=lambda *_args: False,
        ),
        owner=p1,
        area=AreaType.BASE,
    )
    p1.base.extend([brave_mana, second_brave, non_brave_mana])

    assert engine.can_bless(brave_mana, host)
    assert not engine.can_bless(non_brave_mana, host)

    brave_mana.rested = True
    assert not engine.can_bless(brave_mana, host)
    p1.flags.add("turn:pc02_ex02c_allow_rested_bless")
    assert engine.can_bless(brave_mana, host)
    p1.flags.discard("turn:pc02_ex02c_allow_rested_bless")

    brave_mana.rested = False
    forbid_card = _make_card(
        "forbid_bless_watcher",
        effects=[
            EffectSpec(
                EffectTiming.CONTINUOUS,
                lambda *_args: None,
                params={"forbid_opponent_non_core_blessing": True, "core_card_id": "only_this_core"},
                active_areas=(AreaType.FIELD,),
            )
        ],
    )
    forbid_instance = CardInstance(card=forbid_card, owner=p2, area=AreaType.FIELD)
    p2.field.append(forbid_instance)
    assert not engine.can_bless(brave_mana, host)
    p2.field.remove(forbid_instance)

    engine.bless(brave_mana, host)
    assert not engine.can_bless(second_brave, host)


def test_grant_battle_double_magic_synchronous_and_battle_cleanup() -> None:
    engine, p1, p2 = _make_engine()
    listener_calls: list[str] = []
    attacker = CardInstance(
        card=_make_card("p1_attacker", bp=500),
        owner=p1,
        area=AreaType.FIELD,
        summoning_sickness=False,
    )
    watcher = CardInstance(
        card=_make_card(
            "p1_watcher",
            effects=[
                EffectSpec(
                    EffectTiming.ON_CAST_MAGIC,
                    lambda _source, _state, _ctx: listener_calls.append("cast_listener"),
                )
            ],
        ),
        owner=p1,
        area=AreaType.FIELD,
    )
    p1.field.extend([attacker, watcher])

    for i in range(6):
        p1.deck.append(CardInstance(card=_make_card(f"p1_deck_{i}"), owner=p1, area=AreaType.DECK))
        p2.deck.append(CardInstance(card=_make_card(f"p2_deck_{i}"), owner=p2, area=AreaType.DECK))

    magic_card = _make_card(
        "test_draw_flash",
        card_type=CardType.MAGIC,
        color=Color.BLUE,
        flash_timing_ok=True,
        effects=[
            EffectSpec(
                EffectTiming.ON_CAST_MAGIC,
                lambda source, state, _ctx: state.engine.draw(source.owner, 1),
            )
        ],
    )
    p1_magic = CardInstance(card=magic_card, owner=p1, area=AreaType.HAND)
    p2_magic = CardInstance(card=magic_card, owner=p2, area=AreaType.HAND)
    p1.hand.append(p1_magic)
    p2.hand.append(p2_magic)

    engine.state.turn = 3
    attack_target = AttackTarget(AttackTargetKind.FORCE, p2.forces[0])
    engine.declare_attack(attacker, attack_target)
    engine.grant_battle_double_magic(p1)
    assert {"kind": "double_magic_effects", "target": "player"} in engine.player_active_effects(p1)
    assert {"kind": "double_magic_effects", "target": "player"} not in engine.player_active_effects(p2)

    engine.apply_flash_action(p1, Action(kind="play_card", payload={"iid": p1_magic.iid}))
    assert p1_magic.area is AreaType.TRASH
    assert p1_magic in p1.trash
    assert len(p1.hand) == 2
    assert listener_calls == ["cast_listener"]

    # Opponent only receives normal single Magic activation during this battle.
    engine.apply_flash_action(p2, Action(kind="play_card", payload={"iid": p2_magic.iid}))
    assert len(p2.hand) == 1

    # Battle cleanup clears battle:double_magic_effects when the battle finishes.
    engine.resolve_attack_after_flash(attacker, attack_target, blocker=None)
    assert engine.BATTLE_DOUBLE_MAGIC_FLAG not in p1.flags
    assert {"kind": "double_magic_effects", "target": "player"} not in engine.player_active_effects(p1)

    p1_magic_after = CardInstance(card=magic_card, owner=p1, area=AreaType.HAND)
    p1.hand.append(p1_magic_after)
    hand_before = len(p1.hand)
    engine.play_card(p1_magic_after)
    assert len(p1.hand) == hand_before  # -1 played +1 drawn = net 0


def test_grant_battle_double_magic_targeted_flash_and_abort_cleanup_in_session() -> None:
    session = GameSession(seed=4242, mode="god")
    engine = session.engine
    p1, p2 = engine.state.players
    session.debug_control_both = True
    session._clear_prompt()
    p1.field.clear()
    p2.field.clear()
    p1.hand.clear()
    p1.base.clear()
    p2.base.clear()
    for force in (*p1.forces, *p2.forces):
        force.destroyed = False
        force.rested = True
    engine.state.turn = 3
    engine.state.active_idx = 0
    engine.state.step = Step.MAIN

    bp_log: list[int] = []

    def _debuff_target(source: CardInstance, state: GameState, _ctx: Context) -> None:
        targets = state.engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
        for target in targets:
            target.permanent_bp_mod -= 200
            bp_log.append(target.iid)

    targeted_flash = CardInstance(
        card=_make_card(
            "test_targeted_flash",
            card_type=CardType.MAGIC,
            color=Color.YELLOW,
            flash_timing_ok=True,
            effects=[
                EffectSpec(
                    EffectTiming.ON_CAST_MAGIC,
                    _debuff_target,
                    target_kind="enemy_minion",
                    min_targets=1,
                    max_targets=1,
                )
            ],
        ),
        owner=p1,
        area=AreaType.HAND,
        iid=900001,
    )
    attacker = CardInstance(
        card=_make_card("sess_attacker", bp=500),
        owner=p1,
        area=AreaType.FIELD,
        iid=900002,
        summoning_sickness=False,
    )
    enemy1 = CardInstance(card=_make_card("sess_enemy_1", bp=500), owner=p2, area=AreaType.FIELD, iid=900003)
    enemy2 = CardInstance(card=_make_card("sess_enemy_2", bp=500), owner=p2, area=AreaType.FIELD, iid=900004)
    p1.hand.append(targeted_flash)
    p1.field.append(attacker)
    p2.field.extend([enemy1, enemy2])

    session._prompt_main_action()
    attack_option = next(
        opt for opt in session.prompt["options"]
        if opt.get("kind") == "attack"
        and str(opt.get("attacker_iid")) == str(attacker.iid)
    )
    session.choose(session.prompt["id"], attack_option["id"])
    # Choose attack target (Force) if prompted
    if session.prompt is not None and session.prompt["kind"] == "attack_target":
        force_opt = next(opt for opt in session.prompt["options"] if opt.get("kind") == "force")
        session.choose(session.prompt["id"], force_opt["id"])
    # Opponent declines block target / passes first flash priority
    assert session.prompt is not None and session.prompt["kind"] == "flash_action"
    engine.grant_battle_double_magic(p1)
    opp_pass = next(opt for opt in session.prompt["options"] if opt.get("kind") == "flash_pass")
    session.choose(session.prompt["id"], opp_pass["id"])

    # P1 casts targeted Flash Magic during battle -> Activation 1 prompt
    assert session.prompt is not None and session.prompt["kind"] == "flash_action"
    cast_opt = next(
        opt for opt in session.prompt["options"]
        if opt.get("kind") == "play_card"
        and str(opt.get("cardIid", opt.get("iid"))) == str(targeted_flash.iid)
    )
    session.choose(session.prompt["id"], cast_opt["id"])
    assert session.prompt is not None and session.prompt["kind"] == "effect_target"
    opt_e1 = next(opt for opt in session.prompt["options"] if str(opt.get("cardIid")) == str(enemy1.iid))
    session.choose(session.prompt["id"], opt_e1["id"])

    # Activation 2 prompts for a second target before passing priority back to P2
    assert session.prompt is not None and session.prompt["kind"] == "effect_target"
    opt_e2 = next(opt for opt in session.prompt["options"] if str(opt.get("cardIid")) == str(enemy2.iid))
    session.choose(session.prompt["id"], opt_e2["id"])

    assert bp_log == [enemy1.iid, enemy2.iid]
    assert engine.effective_bp(enemy1) == 300
    assert engine.effective_bp(enemy2) == 300
    assert targeted_flash.area is AreaType.TRASH
    assert session.prompt is not None and session.prompt["kind"] == "flash_action"
    assert session.prompt["playerSide"] == Side.P2.name

    # Aborted battle (attacker leaves Field before resolution) must also clear battle:double_magic_effects.
    p1.field.remove(attacker)
    attacker.area = AreaType.TRASH
    p1.trash.append(attacker)
    session._attack.passes = 0
    session._clear_prompt()
    session._continue_attack_flow()
    assert session._attack is None
    assert engine.BATTLE_DOUBLE_MAGIC_FLAG not in p1.flags


def test_blue_07_01_ex03_00_orion_unit_behavior() -> None:
    assert "blue_07_01_EX03_00" in CARD_REGISTRY
    orion_card = CARD_REGISTRY["blue_07_01_EX03_00"]
    assert orion_card.type is CardType.F_MINION
    assert orion_card.printed_color is Color.BLUE
    assert orion_card.cost == {Color.BLUE: 4, Color.COLORLESS: 3}
    assert orion_card.bp == 600
    assert orion_card.dp == 1
    assert orion_card.race_jp == "BS|ジャイアント"
    assert orion_card.keywords == []

    for opp_life, expected_milled in ((3, 10), (4, 0)):
        engine, p1, p2 = _make_engine()
        p2.life = opp_life
        for _ in range(4):
            p1.base.append(CardInstance(card=_make_card("b", card_type=CardType.B_MINION, color=Color.BLUE), owner=p1, area=AreaType.BASE))
        for _ in range(3):
            p1.base.append(CardInstance(card=_make_card("c", card_type=CardType.B_MINION, color=Color.COLORLESS), owner=p1, area=AreaType.BASE))
        for i in range(12):
            p2.deck.append(CardInstance(card=_make_card(f"opp_d_{i}"), owner=p2, area=AreaType.DECK))
        orion = CardInstance(card=orion_card, owner=p1, area=AreaType.HAND)
        p1.hand.append(orion)

        engine.play_card(orion)
        assert orion.area is AreaType.FIELD
        assert len(p2.trash) == expected_milled
        assert len(p2.deck) == 12 - expected_milled


class _QueuedTargetPolicy(PassOnlyPolicy):
    def __init__(self, targets=()):
        self._targets = list(targets)

    def choose_target(self, engine, kind, min_n, max_n, eligible):
        chosen = []
        for target in self._targets:
            if target in eligible and target not in chosen:
                chosen.append(target)
                if len(chosen) == max_n:
                    break
        return chosen


def test_green_06_01_ex03_00_hercules_flash_and_move_boundaries() -> None:
    hercules_card = CARD_REGISTRY["green_06_01_EX03_00"]
    assert Keyword.FLYING in hercules_card.keywords
    assert Keyword.COST_REDUCTION in hercules_card.keywords

    engine, p1, _p2 = _make_engine()
    p1.movement_right_count = 1
    hercules = CardInstance(card=hercules_card, owner=p1, area=AreaType.FIELD, rested=True)
    p1.field.append(hercules)

    # Moving a FLYING Base minion to Field is NOT a summon and must not refresh Hercules.
    flying_base = CardInstance(
        card=_make_card("flying_base", card_type=CardType.B_MINION, color=Color.GREEN, keywords={Keyword.FLYING}),
        owner=p1,
        area=AreaType.BASE,
    )
    p1.base.append(flying_base)
    engine.move_card(flying_base, "base_to_field")
    assert hercules.rested is True

    # Flash-summoning a FLYING minion IS a summon and refreshes Hercules (even on opponent's turn).
    engine.state.active_idx = 1
    p1.base.extend(
        CardInstance(card=_make_card(f"g_mana_{i}", card_type=CardType.B_MINION, color=Color.GREEN), owner=p1, area=AreaType.BASE)
        for i in range(4)
    )
    flash_flying = CardInstance(card=CARD_REGISTRY["yellow_02_01_04_01"], owner=p1, area=AreaType.HAND)
    p1.hand.append(flash_flying)
    p1.base.append(CardInstance(card=_make_card("y_mana", card_type=CardType.B_MINION, color=Color.YELLOW), owner=p1, area=AreaType.BASE))
    engine.apply_flash_action(p1, Action(kind="play_card", payload={"iid": flash_flying.iid}))
    assert flash_flying.area is AreaType.FIELD
    assert hercules.rested is False


def test_red_08_01_ex03_00_gundinos_edge_cases() -> None:
    gundinos_card = CARD_REGISTRY["red_08_01_EX03_00"]
    assert Keyword.COST_REDUCTION in gundinos_card.keywords

    # Protected enemy BP<=400 is not destroyed -> "そうした場合" must NOT draw 1.
    # Only 1 Blue mana -> When Attacking #2 does NOT activate Gundinos.
    engine, p1, p2 = _make_engine()
    engine.state.turn = 2
    gundinos = CardInstance(card=gundinos_card, owner=p1, area=AreaType.FIELD)
    gundinos.summoning_sickness = False
    p1.field.append(gundinos)
    p1.base.append(CardInstance(card=_make_card("r_mana", card_type=CardType.B_MINION, color=Color.RED), owner=p1, area=AreaType.BASE))
    p1.base.append(CardInstance(card=_make_card("b_mana", card_type=CardType.B_MINION, color=Color.BLUE), owner=p1, area=AreaType.BASE))
    p1.forces[0].rested = False
    p1.deck.append(CardInstance(card=_make_card("d0"), owner=p1, area=AreaType.DECK))

    protected_enemy = CardInstance(
        card=_make_card("shielded_enemy", color=Color.WHITE, bp=300),
        owner=p2,
        area=AreaType.FIELD,
    )
    megabison = CardInstance(card=CARD_REGISTRY["white_00_00_04_07"], owner=p2, area=AreaType.BLESSING)
    protected_enemy.blessings.append(megabison)
    p2.field.append(protected_enemy)
    engine.set_policies(_QueuedTargetPolicy([protected_enemy, p1.forces[0]]), PassOnlyPolicy())

    engine.declare_attack(gundinos, AttackTarget(AttackTargetKind.FORCE, p2.forces[0]))
    assert protected_enemy.area is AreaType.FIELD
    assert len(p1.hand) == 0
    assert p1.forces[0].rested is False
    assert gundinos.rested is True

    # 2 Blue mana, but all ally Forces already rested -> Gundinos stays rested.
    engine2, p1_2, p2_2 = _make_engine()
    engine2.state.turn = 2
    gundinos2 = CardInstance(card=gundinos_card, owner=p1_2, area=AreaType.FIELD)
    gundinos2.summoning_sickness = False
    p1_2.field.append(gundinos2)
    p1_2.base.extend(
        CardInstance(card=_make_card(f"b2_{i}", card_type=CardType.B_MINION, color=Color.BLUE), owner=p1_2, area=AreaType.BASE)
        for i in range(2)
    )
    p1_2.forces[0].rested = True
    engine2.declare_attack(gundinos2, AttackTarget(AttackTargetKind.FORCE, p2_2.forces[0]))
    assert gundinos2.rested is True


def test_yellow_02_01_ex03_00_rean_real_brave_vs_non_brave() -> None:
    rean_card = CARD_REGISTRY["yellow_02_01_EX03_00"]
    assert Keyword.COST_REDUCTION in rean_card.keywords

    engine, p1, _p2 = _make_engine()
    p1.movement_right_count = 1
    rean = CardInstance(card=rean_card, owner=p1, area=AreaType.FIELD)
    p1.field.append(rean)

    brave = CardInstance(card=CARD_REGISTRY["white_00_00_04_06"], owner=p1, area=AreaType.BASE)
    non_brave_fail = CardInstance(card=CARD_REGISTRY["red_00_01_02c_01"], owner=p1, area=AreaType.BASE)
    non_brave_ok = CardInstance(card=CARD_REGISTRY["yellow_00_01_02_00"], owner=p1, area=AreaType.BASE)
    p1.base.extend([brave, non_brave_fail, non_brave_ok])

    assert engine.can_bless(brave, rean)
    assert not engine.can_bless(non_brave_fail, rean)
    assert engine.can_bless(non_brave_ok, rean)


def test_yellow_07_01_ex03_02_isfiel_dp_damage_paths() -> None:
    isfiel_card = CARD_REGISTRY["yellow_07_01_EX03_02"]
    assert Keyword.COST_REDUCTION in isfiel_card.keywords

    engine, p1, p2 = _make_engine()
    engine.state.turn = 2
    p1.life = 2
    p2.life = 10
    p2.forces[0].destroyed = True
    isfiel = CardInstance(card=isfiel_card, owner=p1, area=AreaType.FIELD)
    isfiel.summoning_sickness = False
    p1.field.append(isfiel)
    engine.state.present_at_turn_start.add(isfiel.iid)

    # Own-turn DP damage to opponent player heals +2.
    engine.attack(isfiel, AttackTarget(AttackTargetKind.PLAYER, p2), blocker=None)
    assert p2.life == 8
    assert p1.life == 4

    # Non-DP ("effect") damage from Isfiel must NOT heal +2.
    engine._damage_player(p2, 1, source=isfiel, damage_kind="effect")
    assert p1.life == 4

    # Opponent-turn DP damage must NOT heal +2.
    engine.state.active_idx = 1
    engine._damage_player(p2, 1, source=isfiel, damage_kind="minion_dp")
    assert p1.life == 4
