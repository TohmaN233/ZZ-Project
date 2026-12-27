from __future__ import annotations

from typing import Any

from zz.enums import Color
from zz.ex04_helpers import refresh_self_on_morph_spec, register_damage_morph
from zz.pc01 import _card_from_row


CARD_ID = "blue_04_01_EX04_00"


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_damage_morph(
        card,
        colors=(Color.BLUE,),
        races=("仮面",),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」を持つ青のミニオンに変身できる。",
    )
    card.effects.append(
        refresh_self_on_morph_spec(
            official_effect="このミニオンをアクティブにする。",
            official_timing="変身時",
        )
    )
    return card
