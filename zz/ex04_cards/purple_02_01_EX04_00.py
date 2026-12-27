from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "purple_02_01_EX04_00"
OFFICIAL = "お互いのデッキを上から1枚ずつ破棄する。"


def _self_destroyed(source, _state, ctx) -> bool:
    return isinstance(ctx.target, CardInstance) and ctx.target is source


def _mill_both(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None:
        return
    engine.mill_deck(source.owner, 1, source=source)
    opponent = state.players[1 - state.players.index(source.owner)]
    engine.mill_deck(opponent, 1, source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_DESTROY,
            _mill_both,
            condition=_self_destroyed,
            official_effect=OFFICIAL,
            official_timing="破壊時",
        )
    )
    return card
