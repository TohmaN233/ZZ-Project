from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming, build_effect
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_05_01_04_00"
CORE_ID = "colorless_00_00_04_03"


def _has_core(source: CardInstance) -> bool:
    return any(mana.area is AreaType.BLESSING and mana.card.id == CORE_ID for mana in source.blessings)


def _opponent_cannot_rest_or_return(protector: CardInstance, target: CardInstance, operation: str, _state: Any) -> bool:
    return (
        protector is target
        and target.area is AreaType.FIELD
        and _has_core(target)
        and operation in {"rest", "return_to_hand"}
    )


def _self_attacks(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effect_protection = _opponent_cannot_rest_or_return
    card.effects.append(build_effect(
        "return_to_hand",
        EffectTiming.ON_ATTACK,
        condition=_self_attacks,
        target_kind="enemy_minion",
        max_targets=1,
        only_rested=True,
        protection_operation="return_to_hand",
        official_effect="相手のレスト状態であるミニオン1体を手札に戻す。",
        official_timing="アタック時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
