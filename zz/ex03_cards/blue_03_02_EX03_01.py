from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row
from zz.ex03_helpers import require_engine


CARD_ID = "blue_03_02_EX03_01"
DRAW_AMOUNT = 3
DISCARD_AMOUNT = 2


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _draw_then_discard(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    owner = source.owner
    engine.draw(owner, DRAW_AMOUNT)
    needed = min(DISCARD_AMOUNT, len(owner.hand))
    if needed <= 0:
        return
    targets = engine.select_target(owner, "hand_card", needed, needed, source=source)
    for target in targets:
        if target in owner.hand:
            engine.discard_from_hand(owner, target)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _draw_then_discard,
            condition=_self_cast,
            min_targets=DISCARD_AMOUNT,
            max_targets=DISCARD_AMOUNT,
            params={"post_draw_discard_hand": True, "draw_amount": DRAW_AMOUNT},
            official_effect="自分はカードを3枚引く。その後、自分の手札2枚を破棄する。",
            official_timing="メイン",
        )
    )
    return card
