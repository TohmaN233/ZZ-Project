from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_06_01_04_02"


def _white_minion_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or target.area is not AreaType.HAND or source.owner is not target.owner:
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} cost reduction requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.WHITE})


def _opponent_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    attacker = ctx.source
    return (
        source.area is AreaType.FIELD
        and state.active is not source.owner
        and isinstance(attacker, CardInstance)
        and attacker.owner is not source.owner
        and attacker.area is AreaType.FIELD
        and attacker.card.type in (CardType.F_MINION, CardType.B_MINION)
    )


def _refresh_self(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} attack observer requires an Engine")
    engine.refresh_target(source)


def _self_blessed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cost_aura = _white_minion_cost_reduction
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_ATTACK,
            fn=_refresh_self,
            condition=_opponent_attacks,
            official_effect="相手のミニオンがアタックするたび、このミニオンをアクティブにする。",
            official_timing="相手のターン",
            active_areas=(AreaType.FIELD,),
        ),
        build_effect(
            "return_to_hand",
            EffectTiming.ON_BLESS,
            condition=_self_blessed,
            target_kind="enemy_minion",
            max_targets=1,
            color=Color.COLORLESS,
            protection_operation="return_to_hand",
            official_effect="相手の無色のミニオン1体を手札に戻す。",
            official_timing="加護時",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
