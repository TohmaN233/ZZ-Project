from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.ex03_helpers import (
    bless_bs_min_cost,
    configure_brave_card,
    is_self_placed_in_base,
    require_engine,
    summon_matching_from_trash,
)
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_00_00_EX03_04"


def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return is_self_placed_in_base(source, ctx)


def _cost_two_yellow_or_colorless(card: CardInstance, state: Any) -> bool:
    engine = require_engine(state, CARD_ID)
    return (
        card.card.type is CardType.F_MINION
        and sum(card.card.cost.values()) == 2
        and engine._card_color(card.card) in (Color.YELLOW, Color.COLORLESS)
    )


def _summon_from_trash(source: CardInstance, state: Any, _ctx: Context) -> None:
    if source.area is not AreaType.BASE or source not in source.owner.base:
        return
    summon_matching_from_trash(
        source,
        state,
        min_n=3,
        max_n=3,
        predicate=lambda card: _cost_two_yellow_or_colorless(card, state),
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    configure_brave_card(card, row, bless_condition=bless_bs_min_cost(2))
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_PLACE_BASE,
            _summon_from_trash,
            condition=_self_placed,
            target_kind="trash_field_minion",
            min_targets=3,
            max_targets=3,
            params={
                "card_type": CardType.F_MINION,
                "min_cost": 2,
                "max_cost": 2,
                "colors_any": (Color.YELLOW, Color.COLORLESS),
                "puts_targets_on_field": True,
            },
            official_effect="自分のトラッシュにあるコスト2の、黄または無色のフィールド・ミニオンカード3枚を出す。",
            official_timing="配置時",
            active_areas=(AreaType.BASE,),
        )
    )
    return card
