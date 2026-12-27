from __future__ import annotations

from typing import Any

from zz.enums import AreaType, Color, Keyword
from zz.model import card_color
from zz.pc01 import _card_from_row


CARD_ID = "yellow_03_01_EX04_02"


def _protect_yellow_flying(protector, target, operation, state) -> bool:
    if operation != "destroy":
        return False
    engine = getattr(state, "engine", None)
    if engine is None:
        return False
    if protector.area is not AreaType.FIELD or protector not in protector.owner.field:
        return False
    if target.owner is not protector.owner or target.area is not AreaType.FIELD:
        return False
    if card_color(target.card) is not Color.YELLOW:
        return False
    return engine.has_keyword(target, Keyword.FLYING)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effect_protection = _protect_yellow_flying
    return card
