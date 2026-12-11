from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context, Player
from zz.pc01 import _card_from_row


CARD_ID = "blue_07_01_EX03_00"
_MILL_COUNT = 10
_MAX_OPPONENT_LIFE = 3


def _opponent_of(state: Any, owner: Player) -> Player:
    return state.players[1 - state.players.index(owner)]


def _can_mill_opponent_deck(source: CardInstance, state: Any, ctx: Context) -> bool:
    if ctx.source is not source or source.area is not AreaType.FIELD:
        return False
    return _opponent_of(state, source.owner).life <= _MAX_OPPONENT_LIFE


def _mill_opponent_ten(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} mill effect requires an Engine")
    opponent = _opponent_of(state, source.owner)
    if opponent.life > _MAX_OPPONENT_LIFE:
        return
    engine.mill_deck(opponent, _MILL_COUNT, source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _mill_opponent_ten,
            condition=_can_mill_opponent_deck,
            official_effect="相手のデッキを上から10枚破棄する",
            official_timing="召喚時",
            official_condition="相手のプレイヤーのライフが3以下である場合",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
