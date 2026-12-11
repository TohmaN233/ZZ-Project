from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_00_00_04_04"
DRAGON_ID = "red_09_01_04_00"


def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.BASE


def _add_dragon(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} placement requires an Engine")
    engine.add_card_from_outside_to_hand(source.owner, DRAGON_ID)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "《ベース》\n【配置時】\n"
        "「太陽神龍ライジング・アポロドラゴン」1枚を手札に加える。\n"
        "《ベース》\nこのマナは移動できない。"
    )
    card.ability_en = (
        "<Base> [When Placed]\nAdd one The SunDeityDragon Rising-Apollodragon to your hand.\n"
        "<Base>\nThis Minion cannot move."
    )
    card.cannot_move = True
    card.effects.append(EffectSpec(
        EffectTiming.ON_PLACE_BASE,
        _add_dragon,
        condition=_self_placed,
        params={"obtained_from_outside": DRAGON_ID},
        official_effect="「太陽神龍ライジング・アポロドラゴン」1枚を手札に加える。",
        official_timing="配置時",
        active_areas=(AreaType.BASE,),
    ))
    return card
