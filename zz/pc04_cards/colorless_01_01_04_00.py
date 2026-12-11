from __future__ import annotations

from typing import Any

from zz.effects import build_effect, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_01_01_04_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【召喚時】\n自分の移動権を1消費する。消費した場合、無色マナ1つをレスト状態でベースに置く。\n"
        "【常時】\nこのミニオンは移動できない。"
    )
    card.cannot_move = True
    card.effects.append(build_effect(
        "place_colorless_mana",
        EffectTiming.ON_SUMMON,
        condition=_self_summoned,
        rested=True,
        consume_movement_right=True,
        official_effect="自分の移動権を1消費する。消費した場合、無色マナ1つをレスト状態でベースに置く。",
        official_timing="召喚時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
