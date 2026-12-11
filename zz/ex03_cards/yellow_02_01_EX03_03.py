from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import convert_colorless_mana_to_core, register_cost_reduction
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_02_01_EX03_03"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _convert_to_core(source: CardInstance, state: Any, _ctx: Context) -> None:
    convert_colorless_mana_to_core(source, state)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_cost_reduction(card, {Color.YELLOW})
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _convert_to_core,
            condition=_self_summoned,
            target_kind="ally_colorless_nonminion_mana",
            min_targets=1,
            max_targets=1,
            official_effect="自分のミニオンカードでない無色マナ1つを「コア」に変更する。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
