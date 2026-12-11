from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_05_01_04_01"
CORE_ID = "colorless_00_00_04_03"


def _self_attack(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and state.active is source.owner
    )


def _own_minion_wins_battle(source: CardInstance, state: Any, ctx: Context) -> bool:
    winner = ctx.source
    loser = ctx.target
    return (
        source.area is AreaType.FIELD
        and state.active is source.owner
        and isinstance(winner, CardInstance)
        and winner.area is AreaType.FIELD
        and winner.owner is source.owner
        and winner.card.type in (CardType.F_MINION, CardType.B_MINION)
        and isinstance(loser, CardInstance)
        and loser.owner is not source.owner
        and loser.card.type in (CardType.F_MINION, CardType.B_MINION)
    )


def _has_core_in_base(source: CardInstance) -> bool:
    return any(
        mana.area is AreaType.BASE and mana.card.id == CORE_ID
        for mana in source.owner.base
    )


def _resolve_battle_win(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    if _has_core_in_base(source):
        engine.grant_movement_right(source.owner, 1)
        return
    targets = engine.select_target(
        source.owner,
        "ally_base",
        1,
        1,
        filter_fn=lambda target: (
            target.card.type is CardType.MANA_TOKEN
            and engine._mana_color_of(target) is Color.COLORLESS
        ),
        source=source,
    )
    if targets:
        engine.convert_mana_to_core(source.owner, targets[0], source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【自分のターン】\n"
        "自分のベースに「コア」がある場合、自分のミニオンがバトルに勝利するたび、"
        "自分の移動権を1増やす。自分のベースに「コア」がない場合、代わりに"
        "自分のミニオンカードでない無色マナ1つを「コア」に変更する。\n"
        "【アタック時】\n相手は必ずブロックする。"
    )
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_BATTLE_WIN,
            fn=_resolve_battle_win,
            condition=_own_minion_wins_battle,
            target_kind="ally_base",
            min_targets=1,
            max_targets=1,
            params={
                "card_type": CardType.MANA_TOKEN,
                "mana_color": Color.COLORLESS,
                "converted_to": CORE_ID,
            },
            official_effect=(
                "自分のベースに「コア」がある場合、自分のミニオンがバトルに勝利するたび、"
                "自分の移動権を1増やす。ない場合、自分のミニオンカードでない無色マナ1つを"
                "「コア」に変更する。"
            ),
            official_timing="自分のターン",
            active_areas=(AreaType.FIELD,),
        ),
        build_effect(
            "force_block",
            EffectTiming.ON_ATTACK,
            condition=_self_attack,
            target_kind=None,
            official_effect="相手は必ずブロックする。",
            official_timing="アタック時",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
