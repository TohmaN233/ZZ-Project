from __future__ import annotations

from typing import Any

from zz.enums import Color
from zz.ex04_helpers import configure_ex04_bike_card
from zz.pc01 import _card_from_row


CARD_ID = "green_00_00_EX04_02"


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    configure_ex04_bike_card(
        card,
        row,
        mana_color=Color.GREEN,
        place_official_effect="自分の種族「仮面」を持つミニオンがいる場合、自分の移動権を1増やす。",
        extra_morph_official_effect=(
            "自分のミニオンがこのターンに既に変身していても、このミニオンは変身できる。"
            "自分のミニオンがこのターンに1回以上変身している場合、このミニオンが変身するたび、"
            "この［加護］を除外し、緑マナ1つをベースに置く。"
        ),
    )
    return card
