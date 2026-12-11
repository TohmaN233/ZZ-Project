from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_05_01_04_03"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _heal_force(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "ally_force", 1, 1, source=source)
    if targets:
        engine.heal_target(targets[0], 2)


def _force_bp_aura(source: CardInstance, target: CardInstance, _state: Any) -> tuple[int, int]:
    if source is not target or target.area is not AreaType.FIELD:
        return 0, 0
    force_count = sum(not force.destroyed for force in source.owner.forces)
    return 200 * force_count, 0


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.aura = _force_bp_aura
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_heal_force,
        condition=_self_summoned,
        target_kind="ally_force",
        min_targets=1,
        max_targets=1,
        official_effect="自分のフォース1つを2回復する。",
        official_timing="召喚時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
