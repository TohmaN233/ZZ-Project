from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = 'purple_02_01_04_00'


def _self_summoned_or_blessed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _active_bonus(source: CardInstance, state: Any, _ctx: Context) -> str:
    return f"turn:merchant_force_dp:{state.turn}"


def _grant_force_battle_dp(source: CardInstance, state: Any, _ctx: Context) -> None:
    source.flags.add(_active_bonus(source, state, _ctx))


def _force_attack_with_bonus(source: CardInstance, state: Any, ctx: Context) -> bool:
    target = ctx.target
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and state.active is source.owner
        and _active_bonus(source, state, ctx) in source.flags
        and getattr(target, "force", None) is not None
        and target.owner is not source.owner
    )


def _apply_force_battle_dp(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} Force attack effect requires an Engine")
    engine.modify_stat(source, dp_delta=1, duration="battle")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【召喚時】＆【加護時】このターン中、このミニオンに"
        "「このミニオンがフォースにアタックした場合、このバトル中、このミニオンをDP+1する。」を与える。"
    )
    card.effects.extend((
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _grant_force_battle_dp,
            condition=_self_summoned_or_blessed,
            official_effect="このターン中、このミニオンにフォースへのアタック時DP+1を与える。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            EffectTiming.ON_BLESS,
            _grant_force_battle_dp,
            condition=_self_summoned_or_blessed,
            official_effect="このターン中、このミニオンにフォースへのアタック時DP+1を与える。",
            official_timing="加護時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            EffectTiming.ON_ATTACK,
            _apply_force_battle_dp,
            condition=_force_attack_with_bonus,
            official_effect="フォースにアタックした場合、このバトル中、このミニオンをDP+1する。",
            official_timing="常時",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
