from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.pc01 import _card_from_row


CARD_ID = "green_03_02_EX04_00"
OFFICIAL = "相手のBP400以下のミニオン全てをレストする。"


def _rest_low_bp(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or source.area is not AreaType.RESOLVING:
        return
    opponent = state.players[1 - state.players.index(source.owner)]
    for minion in list(opponent.field):
        if minion.area is AreaType.FIELD and engine.effective_bp(minion) <= 400:
            engine.rest_target(minion)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _rest_low_bp,
            active_areas=(AreaType.RESOLVING,),
            official_effect=OFFICIAL,
            official_timing="メイン／フラッシュ",
        )
    )
    return card
