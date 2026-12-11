from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_02_01_04_00"


def _self_blessed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _self_destroyed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return (
        ctx.target is source
        and ctx.effect_carrier is source
        and source.area is AreaType.TRASH
    )


def _give_another_ally_minion_bp(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} BP effect requires an Engine")
    targets = engine.select_target(source.owner, "ally_minion", 1, 1, source=source)
    if targets:
        engine.modify_stat(targets[0], bp_delta=200, duration="permanent")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = "【加護時】&【破壊時】\n他の自分のミニオン1体にBP+200を付与する。"
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_BLESS,
            fn=_give_another_ally_minion_bp,
            condition=_self_blessed,
            target_kind="ally_minion",
            min_targets=1,
            max_targets=1,
            params={"exclude_source": True},
            official_effect="他の自分のミニオン1体にBP+200を付与する。",
            official_timing="加護時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_DESTROY,
            fn=_give_another_ally_minion_bp,
            condition=_self_destroyed,
            target_kind="ally_minion",
            min_targets=1,
            max_targets=1,
            params={"exclude_source": True},
            official_effect="他の自分のミニオン1体にBP+200を付与する。",
            official_timing="破壊時",
            active_areas=(AreaType.TRASH,),
        ),
    ))
    return card
