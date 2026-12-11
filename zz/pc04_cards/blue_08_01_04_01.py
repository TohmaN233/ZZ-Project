from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row
from zz.pc04_cards.blue_05_01_04_01 import blue_reducer_cost_aura


CARD_ID = "blue_08_01_04_01"


def _attacks_opponent_player(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and state.active is source.owner
        and ctx.target in state.players
        and ctx.target is not source.owner
    )


def _mill_three(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    opponent = state.players[1 - state.players.index(source.owner)]
    engine.mill_deck(opponent, 3, source=source)


def _opponent_discarded_costly_field_minion(source: CardInstance, state: Any, ctx: Context) -> bool:
    discarded = ctx.target if isinstance(ctx.target, list) else []
    return (
        source.area is AreaType.FIELD
        and state.active is source.owner
        and ctx.controller is not source.owner
        and any(
            card.card.type is CardType.F_MINION and sum(card.card.cost.values()) >= 5
            for card in discarded
        )
    )


def _refresh_once(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cost_aura = blue_reducer_cost_aura
    card.effects.extend(
        [
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _mill_three,
                condition=_attacks_opponent_player,
                official_effect="相手プレイヤーにアタックしたとき、相手のデッキを上から3枚破棄する。",
                official_timing="自分のターン",
            ),
            EffectSpec(
                EffectTiming.ON_DECK_DISCARD,
                _refresh_once,
                condition=_opponent_discarded_costly_field_minion,
                official_effect="相手のデッキから本来のコスト5以上のフィールド・ミニオンが破棄されるたび、このミニオンをアクティブにする。",
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
        ]
    )
    return card
