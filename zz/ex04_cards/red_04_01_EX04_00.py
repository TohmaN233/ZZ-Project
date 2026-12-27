from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "red_04_01_EX04_00"
OFFICIAL = "自分の種族「モンスター」を持つミニオンが破壊されるたび、このミニオンにBP+100/DP+1を付与する。"


def _own_monster_destroyed(source, _state, ctx) -> bool:
    target = ctx.target
    return (
        source.area is AreaType.FIELD
        and source in source.owner.field
        and isinstance(target, CardInstance)
        and target is not source
        and target.owner is source.owner
        and "モンスター" in (target.card.race_jp or "").split("|")
    )


def _grant_stats(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    engine.modify_stat(source, bp_delta=100, dp_delta=1, duration="permanent")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_DESTROY,
            _grant_stats,
            condition=_own_monster_destroyed,
            official_effect=OFFICIAL,
            official_timing="常時",
        )
    )
    return card
