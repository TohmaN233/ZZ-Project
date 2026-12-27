from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex04_helpers import bless_color_and_race, configure_ex04_base_minion, enqueue_morph_step
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_00_00_EX04_00"
OFFICIAL = "このカードをフィールドに出す。そうした場合、自分のデッキを上から5枚破棄し、種族「仮面」を持つ緑のミニオンに変身する。"
COLORS = (Color.GREEN,)
RACES = ("仮面",)


def _entered_from_base(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or source.area is not AreaType.BASE or source not in source.owner.base:
        return
    if not engine.put_base_card_to_field(source.owner, source, rested=False):
        return
    if source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    engine.mill_deck(source.owner, 5, source=source)
    if source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    enqueue_morph_step(
        source,
        state,
        colors=COLORS,
        races=RACES,
        optional=False,
        official_effect=OFFICIAL,
        official_timing="破壊時",
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    configure_ex04_base_minion(card, row, bless_condition=bless_color_and_race(Color.GREEN, "仮面"))
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_DESTROY,
            _entered_from_base,
            active_areas=(AreaType.BLESSING,),
            params={"granted_by_blessing": True, "source_enters_field": True},
            official_effect=OFFICIAL,
            official_timing="破壊時",
            official_condition="付与能力",
        )
    )
    return card
