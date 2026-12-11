from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex03_helpers import is_on_field, optional_rest_own_force, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_04_01_EX03_00"
_MAX_DESTROY_COST = 2
_ONCE_FLAG = "turn:blue_04_01_EX03_00_force_rest"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _destroy_cost_at_most_two(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        1,
        1,
        filter_fn=lambda target: sum(target.card.cost.values()) <= _MAX_DESTROY_COST,
        source=source,
    )
    if not targets:
        return
    engine.destroy_target(targets[0], source=source)


def _can_rest_force_once(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and state.active is source.owner
        and _ONCE_FLAG not in source.flags
    )


def _rest_force_and_refresh(source: CardInstance, state: Any, _ctx: Context) -> None:
    if _ONCE_FLAG in source.flags:
        return
    force = optional_rest_own_force(source, state)
    if force is None:
        return
    source.flags.add(_ONCE_FLAG)
    if is_on_field(source):
        require_engine(state, CARD_ID).refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _destroy_cost_at_most_two,
                condition=_self_summoned,
                target_kind="enemy_minion",
                min_targets=1,
                max_targets=1,
                params={"max_cost": _MAX_DESTROY_COST, "protection_operation": "destroy"},
                official_effect="相手のコスト2以下のミニオン1体を破壊する。",
                official_timing="召喚時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _rest_force_and_refresh,
                condition=_can_rest_force_once,
                target_kind="ally_force",
                min_targets=0,
                max_targets=1,
                optional=True,
                params={"only_active": True, "once_per_turn_flag": _ONCE_FLAG},
                official_effect="ターンに1回、自分のフォース1つをレストできる。そうした場合、このミニオンをアクティブにする。",
                official_timing="アタック時",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
