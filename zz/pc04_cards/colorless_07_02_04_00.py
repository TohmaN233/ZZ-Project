from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_07_02_04_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _draw_before_return(source: CardInstance, state: Any, _ctx: Context) -> None:
    if state.engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    state.engine.draw(source.owner, 1)


def _return_from_trash(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    selected = engine.select_target(source.owner, "trash_card", 1, 1, source=source)
    if selected:
        engine.add_to_hand(source.owner, selected[0], from_area=AreaType.TRASH)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_return_from_trash,
        condition=_self_summoned,
        target_kind="trash_card",
        min_targets=1,
        max_targets=1,
        pre_target_fn=_draw_before_return,
        params={"pre_target_order": "draw_before_trash_choice"},
        official_effect="自分はカードを1枚引く。その後、自分のトラッシュにあるカード1枚を手札に戻す。",
        official_timing="召喚時",
    ))
    return card
