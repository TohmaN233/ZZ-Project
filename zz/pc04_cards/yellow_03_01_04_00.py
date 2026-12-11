from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_03_01_04_00"


def _selected_for_own_effect(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return (
        source.area is AreaType.FIELD
        and ctx.controller is source.owner
        and ctx.target is source
    )


def _draw_when_selected(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.draw(source.owner, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            timing=EffectTiming.ON_EFFECT_TARGETED,
            fn=_draw_when_selected,
            condition=_selected_for_own_effect,
            official_effect="このミニオンが自分の効果で選択されるたび、自分はカードを1枚引く。",
            official_timing="常時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
