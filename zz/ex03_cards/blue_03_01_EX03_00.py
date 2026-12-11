from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.ex03_helpers import is_on_field, mill_opponent_top
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_03_01_EX03_00"
_MILL_COUNT = 5


def _opponent_used_magic(source: CardInstance, _state: Any, ctx: Context) -> bool:
    used = ctx.source
    return (
        is_on_field(source)
        and isinstance(used, CardInstance)
        and used.card.type is CardType.MAGIC
        and used.owner is not source.owner
    )


def _mill_five(_source: CardInstance, state: Any, _ctx: Context) -> None:
    mill_opponent_top(_source, state, _MILL_COUNT)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.CONTINUOUS,
                lambda _source, _state, _ctx: None,
                params={"keep_rested_forces_active": True},
                official_effect="自分のフォースはレスト状態でも固有能力を発揮する。",
                official_timing="常時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_CARD_USED,
                _mill_five,
                condition=_opponent_used_magic,
                official_effect="相手がマジックを使用するたび、相手のデッキを上から5枚破棄する。",
                official_timing="常時",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
