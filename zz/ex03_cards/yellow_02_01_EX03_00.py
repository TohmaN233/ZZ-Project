from __future__ import annotations

from typing import Any

from zz.enums import AreaType, Color, Keyword
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "yellow_02_01_EX03_00"
_BRAVE_RACE = "ブレイヴ"


def _ignore_brave_bless_condition(target: CardInstance, mana: CardInstance, _state: Any) -> bool:
    return (
        target.area is AreaType.FIELD
        and _BRAVE_RACE in mana.card.race_jp.split("|")
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    if Keyword.COST_REDUCTION not in card.keywords:
        card.keywords.append(Keyword.COST_REDUCTION)
    card.cost_reduction_colors = frozenset({Color.YELLOW})
    card.ignore_bless_condition = _ignore_brave_bless_condition
    return card
