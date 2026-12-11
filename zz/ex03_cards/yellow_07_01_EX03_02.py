from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_07_01_EX03_02"
_DP_HEAL_AMOUNT = 2


def _dealt_dp_damage_on_own_turn(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and source in source.owner.field
        and state.active is source.owner
        and getattr(ctx, "damage_kind", None) == "minion_dp"
        and getattr(ctx, "damage_amount", 0) > 0
    )


def _heal_owner_on_dp_damage(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} heal effect requires an Engine")
    if source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    engine.heal(source.owner, _DP_HEAL_AMOUNT)


def _self_attacks_on_own_turn(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and source in source.owner.field
        and state.active is source.owner
    )


def _grant_battle_double_magic(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} attack effect requires an Engine")
    if source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    engine.grant_battle_double_magic(source.owner)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.deck_buildable = False
    card.ability_jp = (
        "コスト軽減：黄\n"
        "【自分のターン】\n"
        "このミニオンがDPによるダメージを与えるたび、自分のプレイヤーを2回復する。\n"
        "【アタック時】\n"
        "このバトル中、自分のプレイヤーに「自分のマジックの効果は2回発揮する。」を与える。"
    )
    if Keyword.COST_REDUCTION not in card.keywords:
        card.keywords.append(Keyword.COST_REDUCTION)
    card.cost_reduction_colors = frozenset({Color.YELLOW})
    card.effects.extend(
        (
            *(
                EffectSpec(
                    timing,
                    _heal_owner_on_dp_damage,
                    condition=_dealt_dp_damage_on_own_turn,
                    official_effect="このミニオンがDPによるダメージを与えるたび、自分のプレイヤーを2回復する。",
                    official_timing="自分のターン",
                    active_areas=(AreaType.FIELD,),
                )
                for timing in (EffectTiming.ON_DAMAGE_PLAYER, EffectTiming.ON_DAMAGE_FORCE)
            ),
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _grant_battle_double_magic,
                condition=_self_attacks_on_own_turn,
                official_effect="このバトル中、自分のプレイヤーに「自分のマジックの効果は2回発揮する。」を与える。",
                official_timing="アタック時",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
