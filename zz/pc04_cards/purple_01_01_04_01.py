from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_01_01_04_01"


def _self_destroyed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return (
        source.area is AreaType.TRASH
        and ctx.target is source
        and ctx.effect_carrier is source
    )


def _buff_own_red_and_purple_minions(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} destruction requires an Engine")
    for target in list(source.owner.field):
        if (
            target.card.type in (CardType.F_MINION, CardType.B_MINION)
            and target.card.printed_color in (Color.RED, Color.PURPLE)
        ):
            engine.modify_stat(target, bp_delta=200, duration="turn")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【破壊時】\nこのターン中、自分の赤または紫のミニオン全てをBP+200する。\n"
        "【常時】\nこのミニオンはベースに移動するとき、レスト状態で移動する。"
    )
    card.ability_en = (
        "[When Destroyed]\nAll your Red or Purple Minions get +200 BP for this turn.\n"
        "[Passive]\nThis Minion enters the Rest State when it moves to the Base."
    )
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_DESTROY,
            fn=_buff_own_red_and_purple_minions,
            condition=_self_destroyed,
            official_effect="このターン中、自分の赤または紫のミニオン全てをBP+200する。",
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
