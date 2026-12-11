from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming, build_effect
from zz.enums import AreaType
from zz.pc01 import _card_from_row


CARD_ID = "red_04_01_04_00"


def _self_summoned(source, _state: Any, ctx) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        build_effect(
            "destroy_targets",
            EffectTiming.ON_SUMMON,
            condition=_self_summoned,
            target_kind="enemy_minion",
            max_targets=1,
            max_bp=400,
            protection_operation="destroy",
            official_effect="相手のBP400以下のミニオン1体を破壊する。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
