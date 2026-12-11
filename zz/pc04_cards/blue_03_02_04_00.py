from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import Color
from zz.pc01 import _card_from_row


CARD_ID = "blue_03_02_04_00"


def _banish_self(source, state, ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is not None:
        engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.effects.extend((
        build_effect(
            "grant_unblockable",
            EffectTiming.ON_CAST_MAGIC,
            target_kind="ally_minion",
            colors_any=(Color.BLUE, Color.COLORLESS),
        ),
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_banish_self,
            official_effect="このカードを除外する",
            official_timing="メイン",
        ),
    ))
    return card
