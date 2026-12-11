from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import is_on_field, mill_opponent_top, register_cost_reduction
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_08_01_EX03_01"
_MILL_COUNT = 5


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _self_blocked(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        is_on_field(source)
        and state.active is source.owner
        and ctx.source is source
    )


def _mill_five(source: CardInstance, state: Any, _ctx: Context) -> None:
    mill_opponent_top(source, state, _MILL_COUNT)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.deck_buildable = False
    register_cost_reduction(card, {Color.BLUE})
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _mill_five,
                condition=_self_summoned,
                official_effect="相手のデッキを上から5枚破棄する。",
                official_timing="召喚時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_BLOCKED,
                _mill_five,
                condition=_self_blocked,
                official_effect="このミニオンがブロックされるたび、相手のデッキを上から5枚破棄する。",
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
