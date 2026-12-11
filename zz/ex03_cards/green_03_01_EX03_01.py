from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex03_helpers import all_mana_rested, place_cores_to_base, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_03_01_EX03_01"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _place_core_then_maybe_draw(source: CardInstance, state: Any, _ctx: Context) -> None:
    place_cores_to_base(source, state, 1, rested=True)
    if all_mana_rested(source.owner):
        require_engine(state, CARD_ID).draw(source.owner, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _place_core_then_maybe_draw,
            condition=_self_summoned,
            params={"place_outside_base_amount": 1},
            official_effect="自分は「コア」1つをレスト状態でベースに置く。その後、自分のマナ全てがレスト状態の場合、自分はカードを1枚引く。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
