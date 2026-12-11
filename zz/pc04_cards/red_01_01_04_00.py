from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_01_01_04_00"


def _red_bs_field_mate(source: CardInstance, target: CardInstance, state: Any) -> tuple[int, int]:
    engine = state.engine
    if engine is None or source is not target or source.area is not AreaType.FIELD:
        return (0, 0)
    has_mate = any(
        other is not source
        and other.area is AreaType.FIELD
        and other in source.owner.field
        and "BS" in other.card.race_jp.split("|")
        and engine._card_color(other.card) is Color.RED
        for other in source.owner.field
    )
    return (100, 1) if has_mate else (0, 0)


def _rest_when_moved_to_base(source: CardInstance, state: Any, ctx: Context) -> None:
    if ctx.source is not source or source.area is not AreaType.BASE:
        return
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} move effect requires an Engine")
    engine.rest_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【常時】\n自分のフィールドにこのミニオン以外の種族「BS」を持つ赤のミニオンがいる場合、"
        "このミニオンをBP+100/DP+1する。\n"
        "【常時】\nこのミニオンはベースに移動するとき、レスト状態で移動する。"
    )
    card.ability_en = (
        "[Constant]\nIf you have another Red Minion belonging to the BS class in your Field, "
        "this Minion gets +100 BP and +1 DP.\n"
        "[Constant]\nWhen this Minion moves to your Base, it enters Rested."
    )
    card.aura = _red_bs_field_mate
    card.effects.append(EffectSpec(
        EffectTiming.MOVE_TO_BASE,
        _rest_when_moved_to_base,
        condition=lambda source, _state, ctx: ctx.source is source and source.area is AreaType.BASE,
        official_effect="このミニオンはベースに移動するとき、レスト状態で移動する。",
        official_timing="常時",
        active_areas=(AreaType.BASE,),
    ))
    return card
