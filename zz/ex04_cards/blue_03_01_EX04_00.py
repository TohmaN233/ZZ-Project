from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import is_on_field
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_03_01_EX04_00"
OFFICIAL = "自分の移動権を1増やす。"


def _self_event(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and is_on_field(source)


def _gain_movement(source: CardInstance, state: Any, _ctx: Context) -> None:
    if not is_on_field(source):
        return
    engine = getattr(state, "engine", None)
    if engine is None:
        return
    source.owner.movement_right_count += 1


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_damage_morph(
        card,
        colors=(Color.BLUE,),
        races=("仮面",),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」を持つ青のミニオンに変身できる。",
    )
    for timing, label in ((EffectTiming.ON_BLESS, "加護時"), (EffectTiming.ON_MORPH, "変身時")):
        card.effects.append(
            EffectSpec(
                timing,
                _gain_movement,
                condition=_self_event,
                active_areas=(AreaType.FIELD,),
                params={"self_event_only": True},
                official_effect=OFFICIAL,
                official_timing=label,
            )
        )
    return card
