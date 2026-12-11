from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_02_02_04_01"
ENTRY3 = "green_03_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _expiry_marker(turn: int) -> str:
    return f"pc04_mist_expiry:{turn}"


def _prevent_damage_and_advance(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.prevent_player_damage(source.owner, 1)
    # The engine advances the turn counter after both players have completed
    # their turns, so the opponent's immediately following turn has the same
    # counter as the casting turn.
    source.flags.add(_expiry_marker(state.turn))
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, ENTRY3)


def _apply_next_opponent_turn(source: CardInstance, state: Any, _ctx: Context) -> bool:
    return (
        state.active is not source.owner
        and _expiry_marker(state.turn) in source.flags
    )


def _continue_prevention(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    marker = _expiry_marker(state.turn)
    if marker not in source.flags:
        return
    engine.prevent_player_damage(source.owner, 1)
    source.flags.discard(marker)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.deck_buildable = False
    card.effects.extend((
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _prevent_damage_and_advance,
            condition=_self_cast,
            official_effect=(
                "自分のプレイヤーが受けるダメージを1軽減する。このターンの次の相手のターン終了時まで続く。"
                "このカードを除外し、「ジャックの第3魔法：ハーベスト」1枚を手札に加える。"
            ),
            official_timing="メイン",
        ),
        EffectSpec(
            EffectTiming.TURN_START,
            _continue_prevention,
            condition=_apply_next_opponent_turn,
            official_effect="次の相手のターン中、自分のプレイヤーが受けるダメージを1軽減する。",
            official_timing="メイン",
            active_areas=(AreaType.REMOVED,),
        ),
    ))
    return card
