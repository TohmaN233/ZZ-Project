from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_01_00_04_00"


def _count_as_two_on_own_turn(source: CardInstance, state: Any, _ctx: Context) -> bool:
    return (
        source.area is AreaType.FIELD
        and source in source.owner.field
        and state.active is source.owner
    )


def _rest_when_moved_to_base(source: CardInstance, state: Any, ctx: Context) -> None:
    if ctx.source is not source or source.area is not AreaType.BASE:
        return
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} move effect requires an Engine")
    engine.rest_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【自分のターン】\nこのミニオンは［コスト軽減：赤］で2体として数えられる。\n"
        "【常時】\nこのミニオンはベースに移動するとき、レスト状態で移動する。"
    )
    card.ability_en = (
        "[On Your Turn]\nThis Minion counts as two for Red cost reduction.\n"
        "[Constant]\nWhen this Minion moves to your Base, it enters Rested."
    )
    card.effects.extend((
        EffectSpec(
            EffectTiming.CONTINUOUS,
            lambda _source, _state, _ctx: None,
            condition=_count_as_two_on_own_turn,
            params={"cost_reduction_counts_as_two": True, "cost_reduction_color": Color.RED},
            official_effect="このミニオンは［コスト軽減：赤］で2体として数えられる。",
            official_timing="常時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            EffectTiming.MOVE_TO_BASE,
            _rest_when_moved_to_base,
            condition=lambda source, _state, ctx: ctx.source is source and source.area is AreaType.BASE,
            official_effect="このミニオンはベースに移動するとき、レスト状態で移動する。",
            official_timing="常時",
            active_areas=(AreaType.BASE,),
        ),
    ))
    return card
