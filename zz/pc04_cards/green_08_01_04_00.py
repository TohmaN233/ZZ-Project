from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_08_01_04_00"


def _green_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or source.card.id != CARD_ID or source.owner is not target.owner or target.area is not AreaType.HAND:
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.GREEN})


def _minion_entered(source: CardInstance, _state: Any, ctx: Context) -> bool:
    entrant = ctx.source
    return (
        source.area is AreaType.FIELD
        and isinstance(entrant, CardInstance)
        and entrant.area is AreaType.FIELD
        and entrant.card.type in (CardType.F_MINION, CardType.B_MINION)
    )


def _rest_entering_minion(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = state.engine
    entrant = ctx.source
    if engine is None or not isinstance(entrant, CardInstance):
        raise RuntimeError(f"{CARD_ID} requires an Engine and entering Minion")
    if entrant.area is AreaType.FIELD and entrant in entrant.owner.field:
        engine.rest_target(entrant)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cost_aura = _green_cost_reduction
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_ENTER_FIELD,
        fn=_rest_entering_minion,
        condition=_minion_entered,
        official_effect="お互いのミニオンはフィールドに出るときレスト状態で出る。",
        official_timing="常時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
