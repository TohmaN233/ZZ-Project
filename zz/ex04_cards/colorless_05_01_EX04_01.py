from __future__ import annotations

from typing import Any

from zz.enums import Color
from zz.ex04_cards._shard2_local import cost_reduction_when_outnumbered
from zz.ex04_helpers import register_damage_morph
from zz.pc01 import _card_from_row


CARD_ID = "colorless_05_01_EX04_01"


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cost_aura = cost_reduction_when_outnumbered(2)
    register_damage_morph(
        card,
        colors=(Color.COLORLESS,),
        races=("仮面", "ソルジャー"),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」と「ソルジャー」を持つ無色のミニオンに変身できる。",
    )
    return card
