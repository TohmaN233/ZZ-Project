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


def _revive_host(_driver: CardInstance, state: Any, ctx: Context) -> None:
    # The granted clause belongs to the host captured before Bless detached.
    host = ctx.effect_source
    if host is None or host.area is not AreaType.TRASH or host not in host.owner.trash:
        return
    engine = state.engine
    engine.summon_from_trash(host.owner, host, rested=False)
    if host.area is not AreaType.FIELD or host not in host.owner.field:
        return
    engine.mill_deck(host.owner, 5, source=host)
    enqueue_morph_step(
        host,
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
            _revive_host,
            active_areas=(AreaType.BLESSING,),
            params={"granted_by_blessing": True, "source_enters_field": True},
            official_effect=OFFICIAL,
            official_timing="破壊時",
            official_condition="付与能力",
        )
    )
    return card
