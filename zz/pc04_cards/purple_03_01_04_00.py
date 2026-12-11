from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_03_01_04_00"


def _self_destroyed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return (
        source.area is AreaType.TRASH
        and ctx.target is source
        and ctx.effect_carrier is source
    )


def _reduce_enemy_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} destruction effect requires an Engine")
    selected = engine.select_target(
        source.owner,
        "enemy_minion",
        1,
        1,
        source=source,
    )
    if not selected:
        return
    target = selected[0]
    engine.modify_stat(target, bp_delta=-200, duration="turn")
    engine.modify_stat(target, dp_delta=-1, duration="permanent")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = "【破壊時】相手のミニオン1体にBP-200と本来の数値にDP-1を付与する。"
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_DESTROY,
            _reduce_enemy_minion,
            condition=_self_destroyed,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            official_effect="相手のミニオン1体にBP-200と本来の数値にDP-1を付与する。",
            official_timing="破壊時",
            active_areas=(AreaType.TRASH,),
        )
    )
    return card
