from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.ex03_helpers import activate_matching_own_minions
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_02_02_EX03_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _activate_cost_two(source: CardInstance, state: Any, _ctx: Context) -> None:
    activate_matching_own_minions(
        source,
        state,
        lambda minion: sum(minion.card.cost.values()) == 2,
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _activate_cost_two,
            condition=_self_cast,
            params={"all_targets": True},
            official_effect="自分のコスト2のミニオン全てをアクティブにする。",
            official_timing="フラッシュ",
        )
    )
    return card
