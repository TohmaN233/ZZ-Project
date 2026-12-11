from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_04_02_04_02"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _opponent_minions_cannot_attack(source: CardInstance, state: Any, _ctx: Context) -> None:
    opponent = state.players[1 - state.players.index(source.owner)]
    for target in opponent.field:
        if target.area is AreaType.FIELD and target.card.type in (CardType.F_MINION, CardType.B_MINION):
            state.engine.apply_status_flag(target, "turn:pc02_cannot_attack", "debuff")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = "【フラッシュ】\nこのターン中、相手のミニオン全てはアタックできない。"
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_CAST_MAGIC,
        fn=_opponent_minions_cannot_attack,
        condition=_self_cast,
        official_effect="このターン中、相手のミニオン全てはアタックできない。",
        official_timing="フラッシュ",
    ))
    return card
