from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_04_01_04_00"
ABILITY_JP = (
    "【召喚時】＆【破壊時】\n"
    "相手のミニオン全てにBP-100を付与する。\n"
    "《トラッシュ》\n"
    "自分のトラッシュからこのカードを手札に戻す場合、このミニオンを出す。"
)


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _self_destroyed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.target is source and source.area is AreaType.TRASH


def _self_returned_from_trash(source: CardInstance, state: Any, ctx: Context) -> bool:
    engine = state.engine
    if engine is None or ctx.target is not source or source.area is not AreaType.HAND:
        return False
    movement = next(
        (event for event in reversed(engine.zone_move_events) if event.get("card") is source),
        None,
    )
    return bool(
        movement
        and movement.get("from") is AreaType.TRASH
        and movement.get("to") is AreaType.HAND
    )


def _put_self_on_field(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.put_field_minion_from_hand(source.owner, source, rested=False)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    card.effects.extend(
        [
            build_effect(
                "stat_modifier_all",
                EffectTiming.ON_SUMMON,
                condition=_self_summoned,
                target_kind="enemy_minion",
                bp_delta=-100,
                duration="turn",
                official_effect="相手のミニオン全てにBP-100を付与する。",
                official_timing="召喚時",
            ),
            build_effect(
                "stat_modifier_all",
                EffectTiming.ON_DESTROY,
                condition=_self_destroyed,
                target_kind="enemy_minion",
                bp_delta=-100,
                duration="turn",
                active_areas=(AreaType.TRASH,),
                official_effect="相手のミニオン全てにBP-100を付与する。",
                official_timing="破壊時",
            ),
            EffectSpec(
                EffectTiming.ON_RETURN_TO_HAND,
                _put_self_on_field,
                condition=_self_returned_from_trash,
                active_areas=(AreaType.HAND,),
                params={"source_enters_field": True},
                official_effect="自分のトラッシュからこのカードを手札に戻す場合、このミニオンを出す。",
                official_timing="トラッシュから手札に戻る時",
            ),
        ]
    )
    return card
