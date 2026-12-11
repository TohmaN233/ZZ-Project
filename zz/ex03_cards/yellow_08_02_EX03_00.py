from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import Color
from zz.ex03_helpers import opponent_of, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_08_02_EX03_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _apply_wig_bind(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    opponent = opponent_of(state, source.owner)
    engine.apply_turn_colored_minion_action_lock(opponent)
    engine.apply_turn_magic_color_restriction(opponent, (Color.YELLOW,))


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _apply_wig_bind,
            condition=_self_cast,
            official_effect="このターン中、相手の有色のミニオン全てはアタックとブロックができず、相手のプレイヤーに「このプレイヤーは黄以外のマジックカードを使用できない。」を与える。",
            official_timing="フラッシュ",
        )
    )
    return card
