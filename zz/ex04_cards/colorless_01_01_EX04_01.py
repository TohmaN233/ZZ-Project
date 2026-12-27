from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex04_cards._shard2_local import engine_of, enqueue_effect
from zz.ex04_helpers import register_retreat_rested
from zz.model import CardInstance, Context, card_color
from zz.pc01 import _card_from_row


CARD_ID = "colorless_01_01_EX04_01"
_LOOK = "自分のデッキを上から1枚見る。そのカードが青か無色の場合、そのカードをデッキの上か下に戻す。それ以外はデッキの下に戻す。"


def _in_base(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.BASE and source in source.owner.base


def _choose_position(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = engine_of(state)
    owner = source.owner
    if engine is None or not owner.deck or source.area is not AreaType.BASE:
        return
    top = owner.deck[0]
    selected = engine.select_target(owner, "top1_card", 0, 1, source=source)
    if not selected and top in owner.deck:
        owner.deck.remove(top)
        owner.deck.append(top)


def _force_bottom(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = engine_of(state)
    owner = source.owner
    if engine is None or not owner.deck or source.area is not AreaType.BASE:
        return
    top = owner.deck[0]
    engine.select_target(owner, "top1_card", 1, 1, source=source)
    if top in owner.deck:
        owner.deck.remove(top)
        owner.deck.append(top)


def _look(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not _in_base(source, state, ctx) or not source.owner.deck:
        return
    top = source.owner.deck[0]
    color = card_color(top.card)
    if engine is not None and hasattr(engine, "_card_color"):
        color = engine._card_color(top.card)
    matching = color in (Color.BLUE, Color.COLORLESS)
    effect = EffectSpec(
        EffectTiming.MOVE_TO_BASE,
        _choose_position if matching else _force_bottom,
        condition=_in_base,
        target_kind="top1_card",
        min_targets=0 if matching else 1,
        max_targets=1,
        params={"deck_reorder": "top_or_bottom", "announcement_group": "ex04_birth_look"}
        if matching else {"announcement_group": "ex04_birth_look"},
        official_effect=_LOOK,
        official_timing="後退時",
        active_areas=(AreaType.BASE,),
    )
    enqueue_effect(source, state, effect, EffectTiming.MOVE_TO_BASE, ctx)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.retreat_enters_rested = True
    register_retreat_rested(card)
    card.effects.append(
        EffectSpec(
            EffectTiming.MOVE_TO_BASE,
            _look,
            condition=_in_base,
            params={"announcement_group": "ex04_birth_look"},
            official_effect=_LOOK,
            official_timing="後退時",
            active_areas=(AreaType.BASE,),
        )
    )
    return card
