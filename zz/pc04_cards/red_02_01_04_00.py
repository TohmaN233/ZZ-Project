from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming, build_effect
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_02_01_04_00"
BRAVE_RACE = "ブレイヴ"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(build_effect(
        "search_deck_to_hand",
        EffectTiming.ON_SUMMON,
        condition=_self_summoned,
        target_kind="deck_minion",
        race=BRAVE_RACE,
        card_type=CardType.B_MINION,
        optional=True,
        official_effect=(
            "自分はデッキの中から種族「ブレイヴ」を持つベース・ミニオンカード1枚を"
            "公開して手札に加えることができる。その後、自分のデッキをシャッフルする。"
        ),
        official_timing="召喚時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
