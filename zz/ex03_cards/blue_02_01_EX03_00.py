from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.pc01 import _card_from_row


CARD_ID = "blue_02_01_EX03_00"
_SUPPRESS_MAX_COST = 2


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.CONTINUOUS,
            lambda _source, _state, _ctx: None,
            params={"suppress_summon_effects_max_cost": _SUPPRESS_MAX_COST},
            official_effect="お互いのコスト2以下のミニオンの【召喚時】効果は発揮しない。",
            official_timing="常時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
