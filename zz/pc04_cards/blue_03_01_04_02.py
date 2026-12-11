from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming, build_effect
from zz.pc01 import _card_from_row


CARD_ID = "blue_03_01_04_02"


def _self_source(source, state, ctx) -> bool:
    return ctx.source is source


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend((
        build_effect("draw_cards", EffectTiming.ON_SUMMON, condition=_self_source, amount=1),
        build_effect("draw_cards", EffectTiming.ON_BLESS, condition=_self_source, amount=1),
    ))
    return card
