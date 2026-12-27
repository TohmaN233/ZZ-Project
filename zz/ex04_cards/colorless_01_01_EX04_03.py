from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import has_race
from zz.ex04_cards._shard2_local import banish_from_trash, engine_of
from zz.ex04_helpers import register_retreat_rested
from zz.model import CardInstance, Context, card_color
from zz.pc01 import _card_from_row


CARD_ID = "colorless_01_01_EX04_03"
_BANISH = "自分のトラッシュにある種族「仮面」を持つ、白または無色のカード全てを除外する。1枚以上除外した場合、自分はカードを1枚引く。"


def _self_retreated(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.BASE and source in source.owner.base


def _matches(engine: Any, ci: CardInstance) -> bool:
    color = engine._card_color(ci.card) if hasattr(engine, "_card_color") else card_color(ci.card)
    return color in (Color.WHITE, Color.COLORLESS) and has_race(ci, "仮面")


def _banish_and_draw(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not _self_retreated(source, state, ctx):
        return
    banished = 0
    for ci in list(source.owner.trash):
        if ci.area is AreaType.TRASH and _matches(engine, ci) and banish_from_trash(engine, ci):
            banished += 1
    if banished >= 1:
        engine.draw(source.owner, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.retreat_enters_rested = True
    register_retreat_rested(card)
    card.effects.append(
        EffectSpec(
            EffectTiming.MOVE_TO_BASE,
            _banish_and_draw,
            condition=_self_retreated,
            official_effect=_BANISH,
            official_timing="後退時",
            active_areas=(AreaType.BASE,),
        )
    )
    return card
