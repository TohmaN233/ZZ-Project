from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_02_01_04_00"


def _self_attack(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _rest_cost_three(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        1,
        1,
        filter_fn=lambda target: sum(target.card.cost.values()) <= 3,
        source=source,
    )
    if targets:
        engine.rest_target(targets[0])


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(EffectSpec(
        EffectTiming.ON_ATTACK,
        _rest_cost_three,
        condition=_self_attack,
        target_kind="enemy_minion",
        min_targets=1,
        max_targets=1,
        params={"max_cost": 3},
        official_effect="相手のコスト3以下のミニオン1体をレストする。",
        official_timing="アタック時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
