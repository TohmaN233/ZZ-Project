from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_00_00_04_00"
ENTRY1_ID = "purple_01_02_04_00"


def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.BASE


def _add_entry1(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.add_card_from_outside_to_hand(source.owner, ENTRY1_ID)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "《ベース》\\n【配置時】\\n「スカルの第1魔法：チャージ」1枚を手札に加える。\\n"
        "《ベース》\\nこのマナは移動できない。"
    )
    card.ability_en = (
        "<Base> [When Placed] Add one Cainium's Spells, Entry 1: Charge to your hand.\\n"
        "<Base> This Minion Mana cannot move."
    )
    card.cannot_move = True
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_PLACE_BASE,
        fn=_add_entry1,
        condition=_self_placed,
        active_areas=(AreaType.BASE,),
        official_effect="「スカルの第1魔法：チャージ」1枚を手札に加える。このマナは移動できない。",
        official_timing="配置時",
    ))
    return card
