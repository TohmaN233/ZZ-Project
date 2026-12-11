from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_05_01_04_01"
REVIVED_FLAG = "pc04_deathcalabia_revenge_success"
ABILITY_JP = (
    "【破壊時】\n"
    "自分のデッキを上から1枚破棄する。そのカードが[奪命]を持つミニオンカードである場合、"
    "このカードをフィールドに出す。"
)


def _self_destroyed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.target is source and source.area is AreaType.TRASH


def _mill_and_record_revenge(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    source.flags.discard(REVIVED_FLAG)
    discarded = engine.mill_deck(source.owner, 1, source=source)
    if not discarded:
        return
    card = discarded[0]
    if (
        card.card.type in (CardType.F_MINION, CardType.B_MINION)
        and engine.has_keyword(card, Keyword.DEATH_BLOW)
    ):
        source.flags.add(REVIVED_FLAG)


def _has_revenge_card_to_reenter(source: CardInstance, _state: Any, _ctx: Context) -> bool:
    return source.area is AreaType.TRASH and REVIVED_FLAG in source.flags


def _reenter_field(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    try:
        engine.summon_from_trash(source.owner, source, rested=False)
    finally:
        source.flags.discard(REVIVED_FLAG)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    if Keyword.DEATH_BLOW not in card.keywords:
        card.keywords.append(Keyword.DEATH_BLOW)
    card.effects.extend(
        [
            EffectSpec(
                EffectTiming.ON_DESTROY,
                _mill_and_record_revenge,
                condition=_self_destroyed,
                active_areas=(AreaType.TRASH,),
                official_effect="自分のデッキを上から1枚破棄する。",
                official_timing="破壊時",
            ),
            EffectSpec(
                EffectTiming.ON_DESTROY,
                _reenter_field,
                condition=_has_revenge_card_to_reenter,
                active_areas=(AreaType.TRASH,),
                params={"source_enters_field": True},
                official_effect="破棄したカードが[奪命]を持つミニオンカードである場合、このカードをフィールドに出す。",
                official_timing="破壊時",
            ),
        ]
    )
    return card
