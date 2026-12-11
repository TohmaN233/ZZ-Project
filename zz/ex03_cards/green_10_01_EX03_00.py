from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import CORE_ID, is_on_field, register_cost_reduction, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_10_01_EX03_00"
_REST_COUNT = 3


def _self_blocked(source: CardInstance, state: Any, ctx: Context) -> bool:
    return is_on_field(source) and state.active is source.owner and ctx.source is source


def _rest_three_enemies(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        _REST_COUNT,
        _REST_COUNT,
        source=source,
    )
    for target in targets:
        engine.rest_target(target)


def _self_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    return ctx.source is source and state.active is source.owner


def _destroy_core_and_refresh(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    targets = engine.select_target(
        source.owner,
        "ally_base",
        0,
        1,
        filter_fn=lambda target: target.card.id == CORE_ID,
        source=source,
    )
    if not targets:
        return
    target = targets[0]
    engine.destroy_target(target, source=source)
    if target not in source.owner.base and is_on_field(source):
        engine.refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_cost_reduction(card, {Color.GREEN})
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_BLOCKED,
                _rest_three_enemies,
                condition=_self_blocked,
                target_kind="enemy_minion",
                min_targets=_REST_COUNT,
                max_targets=_REST_COUNT,
                params={"protection_operation": "rest"},
                official_effect="このミニオンがブロックされるたび、相手のミニオン3体をレストする。",
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _destroy_core_and_refresh,
                condition=_self_attacks,
                target_kind="ally_base",
                min_targets=0,
                max_targets=1,
                optional=True,
                params={"card_id": CORE_ID, "protection_operation": "destroy"},
                official_effect="自分のベースにある「コア」1つを破壊できる。そうした場合、このミニオンをアクティブにする。",
                official_timing="アタック時",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
