from __future__ import annotations

from typing import Any

from zz.enums import AreaType, Keyword
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "purple_00_01_04_00"


def _cannot_move_on_owner_turn(
    source: CardInstance,
    target: CardInstance,
    action: str,
    state: Any,
) -> bool:
    return (
        source is target
        and source.area is AreaType.FIELD
        and state.active is source.owner
        and action == "move"
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = "奪命\n【自分のターン】\nこのミニオンは移動できない。"
    card.ability_en = "Revenge\n[On Your Turn]\nThis Minion cannot move."
    if Keyword.DEATH_BLOW not in card.keywords:
        card.keywords = [*card.keywords, Keyword.DEATH_BLOW]
    card.action_restriction = _cannot_move_on_owner_turn
    card.deck_buildable = False
    return card
