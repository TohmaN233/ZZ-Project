from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_01_02_04_02"
ENTRY2 = "green_04_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _heal_and_advance(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.heal_target(source.owner, 1)
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, ENTRY2)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.deck_buildable = False
    card.effects.append(EffectSpec(
        EffectTiming.ON_CAST_MAGIC,
        _heal_and_advance,
        condition=_self_cast,
        official_effect=(
            "自分のプレイヤーのライフを1回復する。このカードを除外し、"
            "「ウィップの第2魔法：トリッピング」1枚を手札に加える。"
        ),
        official_timing="メイン",
    ))
    return card
