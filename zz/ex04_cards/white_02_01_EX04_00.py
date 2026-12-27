from __future__ import annotations

from typing import Any

from zz.enums import Color
from zz.ex04_helpers import register_damage_morph
from zz.ex04_cards._shard2_local import rested_own_turn_targetable
from zz.pc01 import _card_from_row


CARD_ID = "white_02_01_EX04_00"


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_damage_morph(
        card,
        colors=(Color.WHITE,),
        races=("仮面",),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」を持つ白のミニオンに変身できる。",
    )
    card.effect_targetable = rested_own_turn_targetable
    return card
