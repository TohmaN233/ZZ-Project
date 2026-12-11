from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex03_helpers import mill_opponent_top
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_00_01_EX03_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _mill_one(source: CardInstance, state: Any, _ctx: Context) -> None:
    mill_opponent_top(source, state, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.deck_buildable = False
    card.cannot_move_on_own_turn = True
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _mill_one,
            condition=_self_summoned,
            official_effect="相手のデッキを上から1枚破棄する。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
