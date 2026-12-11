from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.ex03_helpers import discard_all_hand_and_draw_to_opponent
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_04_02_EX03_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _discard_hand_and_match(source: CardInstance, state: Any, _ctx: Context) -> None:
    discard_all_hand_and_draw_to_opponent(source, state)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _discard_hand_and_match,
            condition=_self_cast,
            official_effect="自分の手札を全て破棄する。1枚以上破棄した場合、自分は相手の手札と同じ枚数になるようにカードを引く。",
            official_timing="メイン",
        )
    )
    return card
