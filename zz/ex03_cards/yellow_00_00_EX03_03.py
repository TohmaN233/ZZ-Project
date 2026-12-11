from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import (
    convert_colorless_mana_to_core,
    is_self_placed_in_base,
    look_top_n_add_all_matching,
    require_engine,
)
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_00_00_EX03_03"
_COST = 2
_ANNOUNCEMENT_GROUP = "magisa_place"
_OFFICIAL_EFFECT = (
    "自分のミニオンカードでない無色マナ1つを「コア」に変更する。"
    "その後、自分のデッキを上から3枚見て、その中のコスト2の黄のカード全てを公開して手札に加える。"
    "残りをランダムにデッキの下に戻す。"
)


def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return is_self_placed_in_base(source, ctx)


def _cost_two_yellow(card: CardInstance, state: Any) -> bool:
    engine = require_engine(state, CARD_ID)
    return sum(card.card.cost.values()) == _COST and engine._card_color(card.card) is Color.YELLOW


def _convert_to_core(source: CardInstance, state: Any, _ctx: Context) -> None:
    if source.area is not AreaType.BASE or source not in source.owner.base:
        return
    convert_colorless_mana_to_core(source, state)


def _look_top_three_cost_two_yellow(source: CardInstance, state: Any, _ctx: Context) -> None:
    if source.area is not AreaType.BASE or source not in source.owner.base:
        return
    look_top_n_add_all_matching(
        source,
        state,
        top_n=3,
        target_kind="top3_card",
        predicate=lambda card: _cost_two_yellow(card, state),
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cannot_move = True
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_PLACE_BASE,
                _convert_to_core,
                condition=_self_placed,
                target_kind="ally_colorless_nonminion_mana",
                min_targets=1,
                max_targets=1,
                params={"announcement_group": _ANNOUNCEMENT_GROUP},
                official_effect=_OFFICIAL_EFFECT,
                official_timing="配置時",
                active_areas=(AreaType.BASE,),
            ),
            EffectSpec(
                EffectTiming.ON_PLACE_BASE,
                _look_top_three_cost_two_yellow,
                condition=_self_placed,
                target_kind="top3_card",
                min_targets=3,
                max_targets=3,
                params={
                    "color": Color.YELLOW,
                    "min_cost": _COST,
                    "max_cost": _COST,
                    "announcement_group": _ANNOUNCEMENT_GROUP,
                },
                official_effect=_OFFICIAL_EFFECT,
                official_timing="配置時",
                active_areas=(AreaType.BASE,),
            ),
        )
    )
    return card
