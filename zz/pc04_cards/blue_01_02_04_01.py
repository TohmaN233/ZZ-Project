from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.pc01 import _card_from_row


CARD_ID = "blue_01_02_04_01"
ENTRY2 = "blue_02_02_04_00"


def _banish_and_add_launch(source, state, ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None:
        return
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, ENTRY2)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.effects.extend((
        build_effect("increase_movement_right", EffectTiming.ON_CAST_MAGIC, amount=1),
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_banish_and_add_launch,
            official_effect="このカードを除外して「クーの第2魔法：ラウンチ」1枚を手札に加える",
            official_timing="メイン",
        ),
    ))
    return card
