from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import BS_RACE, CORE_ID, has_race, is_on_field, place_cores_to_base, register_cost_reduction, require_engine
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "white_08_01_EX03_00"


def _own_turn_end(source: CardInstance, state: Any, _ctx) -> bool:
    return is_on_field(source) and state.active is source.owner


def _activate_bs_then_cores_and_white(source: CardInstance, state: Any, _ctx) -> None:
    engine = require_engine(state, CARD_ID)
    for minion in list(source.owner.field):
        if minion.area is AreaType.FIELD and has_race(minion.card, BS_RACE):
            engine.refresh_target(minion)
    for mana in list(source.owner.base):
        if mana.area is not AreaType.BASE:
            continue
        if mana.card.id == CORE_ID or engine._mana_color_of(mana) is Color.WHITE:
            engine.refresh_target(mana)


def _draw_three(source: CardInstance, state: Any, _ctx) -> None:
    require_engine(state, CARD_ID).draw(source.owner, 3)


def _place_three_cores(source: CardInstance, state: Any, _ctx) -> None:
    place_cores_to_base(source, state, 3, rested=False)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_cost_reduction(card, {Color.WHITE})
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.TURN_END,
                _activate_bs_then_cores_and_white,
                condition=_own_turn_end,
                official_effect="自分の種族「BS」を持つミニオンを全てアクティブにする。その後、自分の「コア」全てと、自分の白マナ全てをアクティブにする。",
                official_timing="自分のターン終了時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_DESTROY,
                _place_three_cores,
                pre_target_fn=_draw_three,
                params={"place_outside_base_amount": 3},
                official_effect="自分はカードを3枚引く。その後、自分のベースに「コア」3つを置く。",
                official_timing="破壊時",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
