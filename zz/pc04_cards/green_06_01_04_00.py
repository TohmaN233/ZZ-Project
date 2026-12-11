from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_06_01_04_00"
EVOKER_RACE = "エヴォーカー"


def _green_evoker_mana_count(source: CardInstance, state: Any) -> int:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    return sum(
        mana.area is AreaType.BASE
        and mana.card.type in (CardType.B_MINION, CardType.F_MINION)
        and EVOKER_RACE in mana.card.race_jp.split("|")
        and engine._mana_color_of(mana) is Color.GREEN
        for mana in source.owner.base
    )


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _rest_affordable_opponents(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    maximum_cost = _green_evoker_mana_count(source, state)
    opponent = state.players[1 - state.players.index(source.owner)]
    for target in list(opponent.field):
        if (
            target.area is AreaType.FIELD
            and target.card.type in (CardType.F_MINION, CardType.B_MINION)
            and sum(target.card.cost.values()) <= maximum_cost
        ):
            engine.rest_target(target)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_rest_affordable_opponents,
        condition=_self_summoned,
        official_effect="相手のコストX以下のミニオン全てをレストする。Xは自分のベースにある種族「エヴォーカー」を持つ緑マナの数と同じとする。",
        official_timing="召喚時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
