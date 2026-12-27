from __future__ import annotations

from typing import Any

from zz.enums import AreaType, Color
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "green_02_01_EX04_00"


def _targetable(target: CardInstance, effect_source: CardInstance | None, state: Any) -> bool:
    if (
        target.area is AreaType.FIELD
        and target.rested
        and state.active is target.owner
        and effect_source is not None
        and effect_source.owner is not target.owner
    ):
        return False
    return True


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_damage_morph(
        card,
        colors=(Color.GREEN,),
        races=("仮面",),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」を持つ緑のミニオンに変身できる。",
    )
    card.effect_targetable = _targetable
    return card
