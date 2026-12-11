from __future__ import annotations

from typing import Any

from zz.enums import AreaType
from zz.effects import EffectSpec, EffectTiming
from zz.pc01 import _card_from_row


CARD_ID = "blue_00_00_04_00"
ENTRY1 = "blue_01_02_04_01"


def _self_source(source, state, ctx) -> bool:
    return ctx.source is source


def _add_foresight(source, state, ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is not None:
        engine.add_card_from_outside_to_hand(source.owner, ENTRY1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cannot_move = True
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_PLACE_BASE,
        fn=_add_foresight,
        condition=_self_source,
        official_effect="「クーの第1魔法：フォーサイト」1枚を手札に加える",
        official_timing="配置時",
        active_areas=(AreaType.BASE,),
    ))
    return card
