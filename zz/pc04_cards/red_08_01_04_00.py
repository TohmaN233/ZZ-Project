from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_08_01_04_00"
CORE_ID = "colorless_00_00_04_03"


def _red_free_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or target.area is not AreaType.HAND or source.owner is not target.owner:
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} cost reduction requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.RED})


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _self_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD and state.active is source.owner


def _self_attacks_with_core(source: CardInstance, state: Any, ctx: Context) -> bool:
    return _self_attacks(source, state, ctx) and any(
        mana.area is AreaType.BLESSING and mana.card.id == CORE_ID for mana in source.blessings
    )


def _destroy_other_dragon_and_sweep(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} summon effect requires an Engine")
    targets = engine.select_target(
        source.owner,
        "ally_minion",
        0,
        1,
        filter_fn=lambda target: target is not source and "ドラゴン" in target.card.race_jp,
        source=source,
    )
    if not targets:
        return
    engine.destroy_target(targets[0], source=source)
    if source.owner.life < 5:
        engine.heal(source.owner, 5 - source.owner.life)
    opponent = state.players[1 - state.players.index(source.owner)]
    for target in list(opponent.field):
        if target.card.type in (CardType.F_MINION, CardType.B_MINION):
            engine.modify_stat(target, bp_delta=-500, duration="turn")


def _destroy_small_enemy(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} attack effect requires an Engine")
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        0,
        1,
        filter_fn=lambda target: engine.effective_bp(target) <= 500,
        source=source,
    )
    if targets:
        engine.destroy_target(targets[0], source=source)


def _draw_for_core_attack(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} Core effect requires an Engine")
    engine.draw(source.owner, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "コスト軽減：赤\n"
        "【召喚時】\n"
        "他の自分の種族「ドラゴン」を持つミニオン1体を破壊できる。そうした場合、自分のプレイヤーのライフを5まで回復し、"
        "このターン中、相手のミニオン全てをBP-500する。\n"
        "【アタック時】\n"
        "相手のBP500以下のミニオン1体を破壊できる。このミニオンに「コア」が付与されている場合、自分はカードを1枚引く。"
    )
    card.cost_aura = _red_free_cost_reduction
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_SUMMON,
            fn=_destroy_other_dragon_and_sweep,
            condition=_self_summoned,
            target_kind="ally_minion",
            min_targets=0,
            max_targets=1,
            optional=True,
            params={"race": "ドラゴン", "exclude_source": True, "protection_operation": "destroy"},
            official_effect=(
                "他の自分の種族「ドラゴン」を持つミニオン1体を破壊できる。そうした場合、自分のプレイヤーのライフを5まで回復し、"
                "このターン中、相手のミニオン全てをBP-500する。"
            ),
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_ATTACK,
            fn=_destroy_small_enemy,
            condition=_self_attacks,
            target_kind="enemy_minion",
            min_targets=0,
            max_targets=1,
            optional=True,
            params={"max_bp": 500, "protection_operation": "destroy"},
            official_effect="相手のBP500以下のミニオン1体を破壊できる。",
            official_timing="アタック時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_ATTACK,
            fn=_draw_for_core_attack,
            condition=_self_attacks_with_core,
            official_effect="このミニオンに「コア」が付与されている場合、自分はカードを1枚引く。",
            official_timing="アタック時",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
