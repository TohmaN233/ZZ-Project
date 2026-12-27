from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.pc01 import _card_from_row


CARD_ID = "red_03_01_EX04_00"
OFFICIAL = "相手のBP200以下のミニオン1体を破壊する。"


def _self_attack(source, state, ctx) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and source in source.owner.field
        and state.active is source.owner
    )


def _destroy_low_bp(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    chosen = engine.select_target(source.owner, "enemy_minion", 0, 1, source=source)
    if chosen and chosen[0].area is AreaType.FIELD:
        engine.destroy_target(chosen[0], source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_ATTACK,
            _destroy_low_bp,
            condition=_self_attack,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            params={"self_event_only": True, "max_bp": 200, "protection_operation": "destroy"},
            official_effect=OFFICIAL,
            official_timing="アタック時",
        )
    )
    return card
