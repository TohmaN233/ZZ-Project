from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.ex03_helpers import (
    is_on_field,
    mill_opponent_top,
    optional_rest_own_force,
    register_cost_reduction,
    require_engine,
)
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_07_01_EX03_01"
_NON_STACKING_KEY = "blue_07_01_EX03_01_mill"


def _enemy_minion_destroyed(source: CardInstance, state: Any, ctx: Context) -> bool:
    target = ctx.target
    return (
        is_on_field(source)
        and state.active is source.owner
        and isinstance(target, CardInstance)
        and target.owner is not source.owner
        and target.card.type in (CardType.F_MINION, CardType.B_MINION)
    )


def _mill_destroyed_cost(source: CardInstance, state: Any, ctx: Context) -> None:
    target = ctx.target
    if not isinstance(target, CardInstance):
        return
    amount = sum(target.card.cost.values())
    if amount <= 0:
        return
    mill_opponent_top(source, state, amount)


def _self_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    return ctx.source is source and state.active is source.owner


def _rest_force_destroy_and_refresh(source: CardInstance, state: Any, _ctx: Context) -> None:
    force = optional_rest_own_force(source, state)
    if force is None:
        return
    engine = require_engine(state, CARD_ID)
    targets = engine.select_target(
        source.owner,
        "enemy_minion_cost_at_most_3",
        1,
        1,
        filter_fn=lambda target: not engine.is_protected_from_card_effect(
            target, source=source, operation="destroy"
        ),
        source=source,
    )
    if targets:
        engine.destroy_target(targets[0], source=source)
    if is_on_field(source):
        engine.refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_cost_reduction(card, {Color.BLUE})
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_DESTROY,
                _mill_destroyed_cost,
                condition=_enemy_minion_destroyed,
                params={"non_stacking_key": _NON_STACKING_KEY},
                official_effect="相手のミニオンが破壊されるたび、そのミニオンのコスト分、相手のデッキを上から破棄する。この効果は重複しない。",
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _rest_force_destroy_and_refresh,
                condition=_self_attacks,
                target_kind="ally_force",
                min_targets=0,
                max_targets=1,
                optional=True,
                params={
                    "only_active": True,
                    "followup_target_kind": "enemy_minion_cost_at_most_3",
                    "followup_protection_operation": "destroy",
                },
                official_effect="自分のフォース1つをレストできる。そうした場合、相手のコスト3以下のミニオン1体を破壊し、このミニオンをアクティブにする。",
                official_timing="アタック時",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
