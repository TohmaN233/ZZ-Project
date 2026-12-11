from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row
from zz.ex03_helpers import require_engine


CARD_ID = "blue_03_02_EX03_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _destroy_lowest_enemy(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    for target in targets:
        engine.destroy_target(target, source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _destroy_lowest_enemy,
            condition=_self_cast,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            params={"lowest_cost": True, "protection_operation": "destroy"},
            official_effect="相手の最もコストの低いミニオン1体を破壊する。",
            official_timing="フラッシュ",
        )
    )
    return card
