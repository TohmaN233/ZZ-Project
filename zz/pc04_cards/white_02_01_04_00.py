from __future__ import annotations

from typing import Any

from zz.enums import AreaType
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "white_02_01_04_00"


def _opponent_cannot_select_during_opponent_turn(
    target: CardInstance,
    source: CardInstance | None,
    state: Any,
) -> bool:
    if source is None:
        return True
    return not (
        target.area is AreaType.FIELD
        and source.owner is not target.owner
        and state.active is not target.owner
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = "【相手のターン】\nこのミニオンは相手の効果で選択できない。"
    card.effect_targetable = _opponent_cannot_select_during_opponent_turn
    return card
