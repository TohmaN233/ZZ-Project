from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming, build_effect
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_05_01_04_04"
CORE_ID = "colorless_00_00_04_03"


def _has_core(target: CardInstance) -> bool:
    return any(mana.area is AreaType.BLESSING and mana.card.id == CORE_ID for mana in target.blessings)


def _opponent_cannot_select(target: CardInstance, effect_source: CardInstance | None, _state: Any) -> bool:
    return (
        target.area is AreaType.FIELD
        and _has_core(target)
        and effect_source is not None
        and effect_source.owner is not target.owner
    )


def _self_blocks(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effect_targetable = lambda target, effect_source, state: not _opponent_cannot_select(
        target, effect_source, state
    )
    card.effects.append(build_effect(
        "rest_targets",
        EffectTiming.ON_BLOCK,
        condition=_self_blocks,
        target_kind="enemy_minion",
        max_targets=1,
        protection_operation="rest",
        official_effect="相手のアクティブ状態であるミニオン1体をレストする。",
        official_timing="ブロック時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
