from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import is_on_field, mill_opponent_top, optional_rest_own_force, register_cost_reduction, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_06_01_EX03_00"


def _friendly_blue_blocked(source: CardInstance, state: Any, ctx: Context) -> bool:
    engine = getattr(state, "engine", None)
    attacker = ctx.source
    return (
        is_on_field(source)
        and state.active is source.owner
        and engine is not None
        and isinstance(attacker, CardInstance)
        and attacker.owner is source.owner
        and engine._card_color(attacker.card) is Color.BLUE
    )


def _mill_five(source: CardInstance, state: Any, _ctx: Context) -> None:
    mill_opponent_top(source, state, 5)


def _self_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    return ctx.source is source and state.active is source.owner


def _rest_force_mill_and_refresh(source: CardInstance, state: Any, _ctx: Context) -> None:
    force = optional_rest_own_force(source, state)
    if force is None:
        return
    mill_opponent_top(source, state, 3)
    if is_on_field(source):
        require_engine(state, CARD_ID).refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.deck_buildable = False
    register_cost_reduction(card, {Color.BLUE})
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_BLOCKED,
                _mill_five,
                condition=_friendly_blue_blocked,
                official_effect="自分の青のミニオンがブロックされるたび、相手のデッキを上から5枚破棄する。",
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _rest_force_mill_and_refresh,
                condition=_self_attacks,
                target_kind="ally_force",
                min_targets=0,
                max_targets=1,
                optional=True,
                params={"only_active": True},
                official_effect="自分のフォース1つをレストできる。そうした場合、相手のデッキを上から3枚破棄し、このミニオンをアクティブにする。",
                official_timing="アタック時",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
