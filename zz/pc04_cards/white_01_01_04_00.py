from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming, build_effect
from zz.enums import AreaType
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "white_01_01_04_00"


def _opponent_turn_destroy_protection(
    protector: CardInstance,
    target: CardInstance,
    operation: str,
    state: Any,
) -> bool:
    return (
        protector is target
        and target.area is AreaType.FIELD
        and state.active is not target.owner
        and operation == "destroy"
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【相手のターン】\nこのミニオンは相手の効果で破壊されない。\n"
        "【常時】\nこのミニオンはベースに移動するとき、レスト状態で移動する。"
    )
    card.effect_protection = _opponent_turn_destroy_protection
    card.effects.append(build_effect(
        "move_to_base_rested",
        EffectTiming.MOVE_TO_BASE,
        official_effect="このミニオンはベースに移動するとき、レスト状態で移動する。",
        official_timing="常時",
        active_areas=(AreaType.BASE,),
    ))
    return card
