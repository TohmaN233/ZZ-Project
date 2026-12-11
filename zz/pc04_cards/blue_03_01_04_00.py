from __future__ import annotations

from typing import Any

from zz.enums import AreaType
from zz.effects import EffectSpec, EffectTiming
from zz.pc01 import _card_from_row


CARD_ID = "blue_03_01_04_00"


def _self_damage_on_own_turn(source, state, ctx) -> bool:
    return ctx.source is source and state.active is source.owner


def _draw_for_damage(source, state, ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is not None:
        engine.draw(source.owner, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_DAMAGE_PLAYER,
            fn=_draw_for_damage,
            condition=_self_damage_on_own_turn,
            official_effect="このミニオンがプレイヤーにダメージを与えるたび、カードを1枚引く",
            official_timing="自分のターン",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_DAMAGE_FORCE,
            fn=_draw_for_damage,
            condition=_self_damage_on_own_turn,
            official_effect="このミニオンがフォースにダメージを与えるたび、カードを1枚引く",
            official_timing="自分のターン",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
