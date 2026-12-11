from __future__ import annotations

from typing import Any

from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "white_07_01_04_00"


def _white_minion_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or target.area is not AreaType.HAND or source.owner is not target.owner:
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} cost reduction requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.WHITE})


def _opponent_cannot_select_own_turn(
    target: CardInstance,
    effect_source: CardInstance | None,
    state: Any,
) -> bool:
    return not (
        target.area is AreaType.FIELD
        and state.active is target.owner
        and effect_source is not None
        and effect_source.owner is not target.owner
        and effect_source.card.type is CardType.MAGIC
    )


def _minions_cannot_activate(source: CardInstance, target: CardInstance, action: str, state: Any) -> bool:
    becoming_active = (
        action == "refresh" and target.area is AreaType.FIELD
    ) or (
        action == "move" and target.area is AreaType.BASE
    )
    return (
        source.area is AreaType.FIELD
        and source in source.owner.field
        and state.active is not source.owner
        and becoming_active
        and target.owner is not source.owner
        and target.card.type in (CardType.F_MINION, CardType.B_MINION)
        and sum(target.card.cost.values()) <= 5
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cost_aura = _white_minion_cost_reduction
    card.effect_targetable = _opponent_cannot_select_own_turn
    card.action_restriction = _minions_cannot_activate
    return card
