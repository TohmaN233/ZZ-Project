from __future__ import annotations

from typing import Any

from zz.enums import Keyword
from zz.pc01 import _card_from_row


CARD_ID = "colorless_00_00_04_03"


def _unconditional_bless(_mana, _target, _state) -> bool:
    return True


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = "加護・条件なし"
    if Keyword.KAGO not in card.keywords:
        card.keywords = [*card.keywords, Keyword.KAGO]
    card.bless_condition = _unconditional_bless
    # Core has no printed base BP/DP; these values apply to its Bless target.
    card.boost_bp = int(str(row.get("boost_bp") or "0").strip())
    card.boost_dp = int(str(row.get("boost_dp") or "0").strip())
    card.deck_buildable = False
    return card
