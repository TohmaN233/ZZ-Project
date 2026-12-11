from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_07_01_04_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _destroy_then_copy_magg(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        1,
        1,
        filter_fn=lambda target: engine.effective_bp(target) <= 600,
        source=source,
    )
    if not targets:
        return
    target = targets[0]
    engine.destroy_target(target, source=source)
    if target.area is AreaType.FIELD and target in target.owner.field:
        return
    create_copy = getattr(engine, "create_minion_copy", None)
    if not callable(create_copy):
        raise RuntimeError(
            "Engine.create_minion_copy is required to create Magg as a real, capacity-aware Minion copy"
        )
    create_copy(source.owner, source, source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_destroy_then_copy_magg,
        condition=_self_summoned,
        target_kind="enemy_minion",
        min_targets=1,
        max_targets=1,
        params={"max_bp": 600, "protection_operation": "destroy", "creates_one_field_minion": True},
        official_effect=(
            "相手のBP600以下のミニオン1体を破壊する。そうした場合、「「溶岩の巨人」マーグ」1体を出す。"
        ),
        official_timing="召喚時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
