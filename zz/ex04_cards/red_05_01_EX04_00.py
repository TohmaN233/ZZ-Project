from __future__ import annotations

from typing import Any

from zz.enums import AreaType, Color
from zz.pc01 import _card_from_row


CARD_ID = "red_05_01_EX04_00"


def _free_cost_to_zero(source, target, state) -> int:
    if source is not target or source.area is not AreaType.HAND:
        return 0
    if state.active is not source.owner:
        return 0
    if "summoned_cost_5_minion_this_turn" not in source.owner.flags:
        return 0
    return -source.card.cost.get(Color.COLORLESS, 0)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cost_aura = _free_cost_to_zero
    return card
