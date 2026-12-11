from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_03_01_04_02"


def _return_this_card_to_field(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.target is source and source.area is AreaType.TRASH


def _replacement_is_engine_handled(source: CardInstance, state: Any, _ctx: Context) -> None:
    """Marker consumed by Engine.add_to_hand before hand-cap processing."""
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} Trash replacement requires an Engine")
    # The replacement itself occurs in Engine.add_to_hand so Trash-to-Field
    # keeps its original event and capacity semantics.


def _opponent_turn_entry(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and state.active is not source.owner
    )


def _draw_on_opponent_turn_entry(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} entry effect requires an Engine")
    engine.draw(source.owner, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【相手のターン】このミニオンがフィールドに出るたび、自分はカードを1枚引く。\n"
        "《トラッシュ》自分のトラッシュからこのカードを手札に戻す場合、このミニオンを出す。"
    )
    card.effects.extend((
        EffectSpec(
            EffectTiming.ON_ENTER_FIELD,
            _draw_on_opponent_turn_entry,
            condition=_opponent_turn_entry,
            official_effect="相手のターン、このミニオンがフィールドに出るたび、自分はカードを1枚引く。",
            official_timing="相手のターン",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            EffectTiming.ON_RETURN_TO_HAND,
            _replacement_is_engine_handled,
            condition=_return_this_card_to_field,
            params={"return_from_trash_enters_field": True},
            official_effect="自分のトラッシュからこのカードを手札に戻す場合、このミニオンを出す。",
            official_timing="トラッシュ",
            active_areas=(AreaType.TRASH,),
        ),
    ))
    return card
