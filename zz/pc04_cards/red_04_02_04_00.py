from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming, build_effect
from zz.enums import AreaType
from zz.model import Context
from zz.pc01 import _card_from_row


CARD_ID = "red_04_02_04_00"
ABILITY_JP = (
    "【メイン】/【フラッシュ】\n"
    "このターン中、相手のミニオン1体をBP-300する。その後、このターン中、"
    "相手のミニオン1体をBP-200する。"
)


def _self_cast(source, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    card.main_timing_ok = True
    card.flash_timing_ok = True
    card.effects.extend((
        build_effect(
            "stat_modifier",
            EffectTiming.ON_CAST_MAGIC,
            condition=_self_cast,
            target_kind="enemy_minion",
            bp_delta=-300,
            duration="turn",
            official_effect="このターン中、相手のミニオン1体をBP-300する。",
            official_timing="メイン/フラッシュ",
            active_areas=(AreaType.RESOLVING,),
        ),
        build_effect(
            "stat_modifier",
            EffectTiming.ON_CAST_MAGIC,
            condition=_self_cast,
            target_kind="enemy_minion",
            bp_delta=-200,
            duration="turn",
            official_effect="このターン中、相手のミニオン1体をBP-200する。",
            official_timing="メイン/フラッシュ",
            active_areas=(AreaType.RESOLVING,),
        ),
    ))
    return card
