from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_01_01_04_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _self_destroyed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return (
        source.area is AreaType.TRASH
        and ctx.target is source
        and ctx.effect_carrier is source
    )


def _discard_one_from_deck(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.mill_deck(source.owner, 1, source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_SUMMON,
            fn=_discard_one_from_deck,
            condition=_self_summoned,
            official_effect="自分のデッキを上から1枚破棄する。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_DESTROY,
            fn=_discard_one_from_deck,
            condition=_self_destroyed,
            official_effect="自分のデッキを上から1枚破棄する。",
            official_timing="破壊時",
        ),
        build_effect(
            "move_to_base_rested",
            EffectTiming.MOVE_TO_BASE,
            official_effect="このミニオンはベースに移動するとき、レスト状態で移動する。",
            official_timing="常時",
        ),
    ))
    return card
