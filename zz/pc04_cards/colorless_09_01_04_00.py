from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_09_01_04_00"
ARCANA_USED_FLAG = "turn:pc04_arcana_card_used"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _action_restriction(source: CardInstance, target: CardInstance, action: str, state: Any) -> bool:
    return (
        source is target
        and source.area is AreaType.FIELD
        and state.active is source.owner
        and action in {"attack", "move"}
        and ARCANA_USED_FLAG not in source.owner.flags
    )


def _destroy_a_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "any_minion", 1, 1, source=source)
    if targets:
        engine.destroy_target(targets[0], source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_destroy_a_minion,
        condition=_self_summoned,
        target_kind="any_minion",
        min_targets=1,
        max_targets=1,
        params={"protection_operation": "destroy"},
        official_effect="ミニオン1体を破壊する。",
        official_timing="召喚時",
    ))
    card.action_restriction = _action_restriction
    return card
