from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import Color
from zz.ex03_helpers import register_cost_reduction, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_04_02_EX03_01"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _rest_enemy_then_activate_own(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    owner = source.owner
    for target in engine.select_target(owner, "enemy_minion", 1, 1, source=source):
        engine.rest_target(target)
    for target in engine.select_target(owner, "ally_minion", 1, 1, source=source):
        engine.refresh_target(target)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.deck_buildable = False
    register_cost_reduction(card, {Color.GREEN})
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _rest_enemy_then_activate_own,
            condition=_self_cast,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            params={
                "protection_operation": "rest",
                "followup_target_kind": "ally_minion",
                "followup_max_targets": 1,
            },
            official_effect="相手のミニオン1体をレストする。その後、自分のミニオン1体をアクティブにする。",
            official_timing="フラッシュ",
        )
    )
    return card
