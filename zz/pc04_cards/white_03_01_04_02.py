from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_03_01_04_02"


def _self_event(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _opponent_turn_low_cost_win(source: CardInstance, state: Any, ctx: Context) -> bool:
    loser = ctx.target
    return (
        ctx.source is source
        and state.active is not source.owner
        and isinstance(loser, CardInstance)
        and loser.card.type in (CardType.F_MINION, CardType.B_MINION)
        and sum(loser.card.cost.values()) <= 2
    )


def _refresh_after_win(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【召喚時】\n自分のフォース1つを1回復する。\n"
        "【相手のターン】\nこのミニオンがコスト2以下のミニオンとのバトルに勝利するたび、このミニオンをアクティブにする。"
    )
    card.effects.extend((
        build_effect(
            "heal_targets",
            EffectTiming.ON_SUMMON,
            condition=_self_event,
            target_kind="ally_force",
            min_targets=1,
            max_targets=1,
            amount=1,
            official_effect="自分のフォース1つを1回復する。",
            official_timing="召喚時",
        ),
        EffectSpec(
            timing=EffectTiming.ON_BATTLE_WIN,
            fn=_refresh_after_win,
            condition=_opponent_turn_low_cost_win,
            official_effect="このミニオンをアクティブにする。",
            official_timing="バトル勝利時",
            official_condition="相手のターン中、このミニオンがコスト2以下のミニオンとのバトルに勝利するたび",
        ),
    ))
    return card
