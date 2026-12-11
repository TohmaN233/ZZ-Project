from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming, build_effect
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_03_01_04_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _self_blessed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and isinstance(ctx.target, CardInstance)
        and ctx.target.area is AreaType.BLESSING
        and ctx.target in source.blessings
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    for timing, condition, label in (
        (EffectTiming.ON_SUMMON, _self_summoned, "召喚時"),
        (EffectTiming.ON_BLESS, _self_blessed, "加護時"),
    ):
        card.effects.append(build_effect(
            "stat_modifier",
            timing,
            condition=condition,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            bp_delta=-200,
            duration="turn",
            official_effect="このターン中、相手のミニオン1体をBP-200する。",
            official_timing=label,
            active_areas=(AreaType.FIELD,),
        ))
    return card
