from __future__ import annotations

from typing import Any

from zz.pc01 import _card_from_row


CARD_ID = "red_02_01_04_02"
OFFICIAL_ABILITY_JP = "連携：「エヴォーカー」"


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    # The Japanese card face prints the full race name. The OCR row truncates
    # it to 「エヴォカ」, which would never match the Evoker Mana placed in Base.
    official_row = dict(row)
    official_row["ability_jp"] = OFFICIAL_ABILITY_JP
    official_row["ability_en"] = "Chain: Evoker"
    card = _card_from_row(official_row, infer_effects=False)
    return card
