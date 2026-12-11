from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_02_01_04_01"
SWITCH_RACE = "デーモン"
DRAW_MANA_RACES = frozenset(("BS", "カードバトラー"))


def _eligible_base_race_mana(source: CardInstance) -> bool:
    return any(
        mana.card.type is CardType.B_MINION
        and bool(DRAW_MANA_RACES.intersection(mana.card.race_jp.split("|")))
        for mana in source.owner.base
    )


def _self_summoned_with_race_mana(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and _eligible_base_race_mana(source)
    )


def _switched_to_demon_with_race_mana(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return (
        ctx.switch_source is source
        and source.area is AreaType.FIELD
        and _eligible_base_race_mana(source)
    )


def _draw_one(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} draw effect requires an Engine")
    engine.draw(source.owner, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【召喚時】＆【スイッチ：「デーモン」】自分の種族「BS」または「カードバトラー」を持つ"
        "マナがある場合、自分はカードを1枚引く。"
    )
    card.effects.extend((
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _draw_one,
            condition=_self_summoned_with_race_mana,
            official_effect="自分の種族「BS」または「カードバトラー」を持つマナがある場合、自分はカードを1枚引く。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _draw_one,
            condition=_switched_to_demon_with_race_mana,
            params={"ex02c_switch_races": (SWITCH_RACE,)},
            official_effect="自分の種族「BS」または「カードバトラー」を持つマナがある場合、自分はカードを1枚引く。",
            official_timing="スイッチ：「デーモン」",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
