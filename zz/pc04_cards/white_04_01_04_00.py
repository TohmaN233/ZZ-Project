from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_04_01_04_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _grant_reawaken(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    for target in list(source.owner.field):
        if (
            target.area is AreaType.FIELD
            and target.card.type is CardType.F_MINION
            and "BS" in target.card.race_jp.split("|")
            and engine._card_color(target.card) in (Color.RED, Color.WHITE)
        ):
            engine.add_keyword(target, Keyword.REAWAKEN, duration="permanent")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    face = dict(row)
    face["ability_jp"] = (
        "連携：「ブレイヴ」\n【召喚時】\n"
        "自分の種族「BS」を持つ、赤または白のミニオン全てに［再起］を付与する。"
    )
    card = _card_from_row(face, infer_effects=False)
    card.ability_jp = (
        "連携：「ブレイヴ」\n【召喚時】\n"
        "自分の種族「BS」を持つ、赤または白のミニオン全てに［再起］を付与する。"
    )
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_grant_reawaken,
        condition=_self_summoned,
        official_effect="自分の種族「BS」を持つ、赤または白のミニオン全てに［再起］を付与する。",
        official_timing="召喚時",
    ))
    return card
