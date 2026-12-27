from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import is_on_field
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_03_01_EX04_00"
OFFICIAL = "緑マナ1つをベースに置く。"


def _self_morph(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and is_on_field(source)


def _place_green_mana(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    replace_iid = engine.select_base_replacement_iid(source.owner, source)
    engine.place_generated_colorless_mana(
        source.owner,
        replace_base_iid=replace_iid,
        rested=False,
        mana_color=Color.GREEN,
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_damage_morph(
        card,
        colors=(Color.GREEN,),
        races=("仮面",),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」を持つ緑のミニオンに変身できる。",
    )
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_MORPH,
            _place_green_mana,
            condition=_self_morph,
            active_areas=(AreaType.FIELD,),
            params={"place_outside_base_amount": 1, "ex04_mana_color": Color.GREEN},
            official_effect=OFFICIAL,
            official_timing="変身時",
        )
    )
    return card
