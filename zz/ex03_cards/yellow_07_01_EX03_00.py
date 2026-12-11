from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.ex03_helpers import is_on_field, register_cost_reduction, require_engine, return_trash_magic_to_hand
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_07_01_EX03_00"


def _any_magic_used(source: CardInstance, _state: Any, ctx: Context) -> bool:
    used = ctx.source
    return (
        is_on_field(source)
        and isinstance(used, CardInstance)
        and used.card.type is CardType.MAGIC
    )


def _refresh_self(source: CardInstance, state: Any, _ctx: Context) -> None:
    if not is_on_field(source):
        return
    require_engine(state, CARD_ID).refresh_target(source)


def _opponent_dp_hit_owner(source: CardInstance, state: Any, ctx: Context) -> bool:
    attacker = ctx.source
    return (
        is_on_field(source)
        and state.active is not source.owner
        and ctx.target is source.owner
        and isinstance(attacker, CardInstance)
        and attacker.owner is not source.owner
        and getattr(ctx, "damage_kind", None) == "minion_dp"
        and getattr(ctx, "damage_amount", 0) > 0
    )


def _return_yellow_magic(source: CardInstance, state: Any, _ctx: Context) -> None:
    if not is_on_field(source):
        return
    return_trash_magic_to_hand(source, state, color=Color.YELLOW)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_cost_reduction(card, {Color.YELLOW})
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_CARD_USED,
                _refresh_self,
                condition=_any_magic_used,
                official_effect="自分か相手がマジックを使用するたび、このミニオンをアクティブにする。",
                official_timing="常時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_DAMAGE_PLAYER,
                _return_yellow_magic,
                condition=_opponent_dp_hit_owner,
                target_kind="trash_magic",
                min_targets=1,
                max_targets=1,
                params={"card_type": CardType.MAGIC, "color": Color.YELLOW},
                official_effect="自分のプレイヤーに相手のミニオンからDPによるダメージが与えられるたび、自分のトラッシュにある黄のマジックカード1枚を手札に戻す。",
                official_timing="相手のターン",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
