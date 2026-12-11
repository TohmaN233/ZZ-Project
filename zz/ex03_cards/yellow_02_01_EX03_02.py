from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex03_helpers import look_top_one_add_if_matches
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_02_01_EX03_02"
_COST = 2


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _look_top_cost_two(source: CardInstance, state: Any, _ctx: Context) -> None:
    look_top_one_add_if_matches(
        source,
        state,
        lambda card: sum(card.card.cost.values()) == _COST,
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _look_top_cost_two,
            condition=_self_summoned,
            target_kind="top1_card",
            min_targets=1,
            max_targets=1,
            params={"min_cost": _COST, "max_cost": _COST},
            official_effect="自分のデッキを上から1枚見て、コスト2のカードの場合、公開して手札に加える。それ以外の場合、デッキの下に戻す。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
