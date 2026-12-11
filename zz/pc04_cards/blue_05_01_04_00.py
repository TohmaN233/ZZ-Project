from __future__ import annotations

from typing import Any

from zz.enums import AreaType, CardType, Keyword
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "blue_05_01_04_00"


def _reduce_magic_free_cost(source: CardInstance, target: CardInstance, state: Any) -> int:
    if (
        source.area is not AreaType.FIELD
        or target.area is not AreaType.HAND
        or target.card.type is not CardType.MAGIC
        or source.owner is not target.owner
    ):
        return 0
    return -2


def _unblockable_after_blue_magic(source: CardInstance, target: CardInstance, state: Any) -> list[Keyword]:
    if (
        source.area is AreaType.FIELD
        and target is source
        and target.area is AreaType.FIELD
        and state.active is source.owner
        and "cast_blue_magic_this_turn" in source.owner.flags
    ):
        return [Keyword.UNBLOCKABLE]
    return []


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cost_aura = _reduce_magic_free_cost
    card.keyword_aura = _unblockable_after_blue_magic
    return card
