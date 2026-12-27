from __future__ import annotations

from typing import Any

from zz.ex04_helpers import build_token_card


CARD_ID = "yellow_02_03_EX04_00"


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    return build_token_card(row)
