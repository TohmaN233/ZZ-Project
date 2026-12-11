from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_06_01_04_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _white_evoker_mana_count(source: CardInstance, engine: Any) -> int:
    return sum(
        mana.area is AreaType.BASE
        and engine._mana_color_of(mana) is Color.WHITE
        and "エヴォーカー" in mana.card.race_jp.split("|")
        for mana in source.owner.base
    )


def _draw_for_forces(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    if _white_evoker_mana_count(source, engine) < 2:
        return
    force_count = sum(not force.destroyed for force in source.owner.forces)
    if force_count:
        engine.draw(source.owner, force_count)


def _eligible_ally(source: CardInstance, target: CardInstance, engine: Any) -> bool:
    return (
        source.area is AreaType.FIELD
        and target.owner is source.owner
        and target.area is AreaType.FIELD
        and target.card.type in (CardType.F_MINION, CardType.B_MINION)
        and engine._card_color(target.card) in (Color.WHITE, Color.COLORLESS)
    )


def _stat_aura(source: CardInstance, target: CardInstance, state: Any) -> tuple[int, int]:
    engine = state.engine
    if engine is not None and _eligible_ally(source, target, engine):
        return 100, 0
    return 0, 0


def _keyword_aura(source: CardInstance, target: CardInstance, state: Any) -> list[Keyword]:
    engine = state.engine
    return [Keyword.REAWAKEN] if engine is not None and _eligible_ally(source, target, engine) else []


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.aura = _stat_aura
    card.keyword_aura = _keyword_aura
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_draw_for_forces,
        condition=_self_summoned,
        official_effect=(
            "自分の種族「エヴォーカー」を持つ白マナが2つ以上ある場合、"
            "自分のフォース1つ毎に自分はカードを1枚引く。"
        ),
        official_timing="召喚時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
