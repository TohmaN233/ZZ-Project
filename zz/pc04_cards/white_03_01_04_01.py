from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_03_01_04_01"


def _self_event(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _gain_bp(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.modify_stat(source, bp_delta=100, duration="permanent")


def _has_white_evoker_mana(source: CardInstance, state: Any) -> bool:
    engine = state.engine
    if engine is None:
        return False
    return any(
        mana.area is AreaType.BASE
        and mana.owner is source.owner
        and "エヴォーカー" in mana.card.race_jp.split("|")
        and engine._mana_color_of(mana) is Color.WHITE
        for mana in source.owner.base
    )


def _win_effect_condition(source: CardInstance, state: Any, ctx: Context) -> bool:
    loser = ctx.target
    return (
        ctx.source is source
        and state.active is source.owner
        and isinstance(loser, CardInstance)
        and loser.card.type in (CardType.F_MINION, CardType.B_MINION)
        and sum(loser.card.cost.values()) <= 2
        and _has_white_evoker_mana(source, state)
    )


def _damage_opponent(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    opponent = state.players[1 - state.players.index(source.owner)]
    engine._damage_player(opponent, 1, source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【アタック時】&【ブロック時】\nこのミニオンにBP+100を付与する。\n"
        "【自分のターン】\n自分の種族「エヴォーカー」を持つ白マナがある場合、このミニオンがバトルに勝利するたび、"
        "相手のプレイヤーに1ダメージを与える。"
    )
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_ATTACK,
            fn=_gain_bp,
            condition=_self_event,
            official_effect="このミニオンにBP+100を付与する。",
            official_timing="アタック時",
        ),
        EffectSpec(
            timing=EffectTiming.ON_BLOCK,
            fn=_gain_bp,
            condition=_self_event,
            official_effect="このミニオンにBP+100を付与する。",
            official_timing="ブロック時",
        ),
        EffectSpec(
            timing=EffectTiming.ON_BATTLE_WIN,
            fn=_damage_opponent,
            condition=_win_effect_condition,
            official_effect="相手のプレイヤーに1ダメージを与える。",
            official_timing="バトル勝利時",
            official_condition="自分のターン中、自分の種族「エヴォーカー」を持つ白マナがある場合",
        ),
    ))
    return card
