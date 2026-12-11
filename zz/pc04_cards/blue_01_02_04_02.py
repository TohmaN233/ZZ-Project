from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import CardType, Color
from zz.pc01 import _card_from_row


CARD_ID = "blue_01_02_04_02"
ENTRY2 = "blue_03_02_04_01"


def _banish_and_add_water_shoot(source, state, ctx) -> None:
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
        build_effect(
            "look_top_to_hand",
            EffectTiming.ON_CAST_MAGIC,
            target_kind="top4_card",
            top_n=4,
            card_type=CardType.MAGIC,
            color=Color.BLUE,
        ),
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_banish_and_add_water_shoot,
            official_effect="このカードを除外して「マリンの第2魔法：ウォーターシュート」1枚を手札に加える",
            official_timing="メイン",
        ),
    ))
    return card
