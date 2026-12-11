from __future__ import annotations

from typing import Any

from zz.enums import AreaType
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "white_02_01_04_02"


def _cannot_move_on_opponent_turn(
    source: CardInstance,
    target: CardInstance,
    action: str,
    state: Any,
) -> bool:
    return (
        source is target
        and source.area is AreaType.FIELD
        and source in source.owner.field
        and state.active is not source.owner
        and action == "move"
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = "【相手のターン】\nこのミニオンは移動できない。"
    card.action_restriction = _cannot_move_on_opponent_turn
    return card
