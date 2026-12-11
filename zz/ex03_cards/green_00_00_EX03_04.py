from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Keyword
from zz.ex03_helpers import bless_bs_min_cost, configure_brave_card
from zz.pc01 import _card_from_row


CARD_ID = "green_00_00_EX03_04"


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    configure_brave_card(
        card,
        row,
        bless_condition=bless_bs_min_cost(4),
        granted_keywords=(Keyword.PENETRATE,),
    )
    card.effects.append(
        EffectSpec(
            EffectTiming.CONTINUOUS,
            lambda *_args: None,
            params={"granted_by_blessing": True, "grants_keywords": (Keyword.PENETRATE,)},
            official_effect="［貫通］",
            official_timing="付与能力",
            active_areas=(AreaType.BLESSING,),
        )
    )
    return card
