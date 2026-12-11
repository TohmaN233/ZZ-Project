from __future__ import annotations

from typing import Any

from zz.effects import build_effect, EffectTiming
from zz.enums import AreaType, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_03_01_04_00"
EVOKER_RACE = "エヴォーカー"


def _evoker_mana_count(source: CardInstance) -> int:
    return sum(
        mana.area is AreaType.BASE and EVOKER_RACE in mana.card.race_jp.split("|")
        for mana in source.owner.base
    )


def _own_summon_with_evoker(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and _evoker_mana_count(source) > 0


def _self_evoker_stat_aura(source: CardInstance, target: CardInstance, _state: Any) -> tuple[int, int]:
    if source is not target or _evoker_mana_count(source) < 3:
        return 0, 0
    return 200, 1


def _self_evoker_keyword_aura(source: CardInstance, target: CardInstance, _state: Any) -> list[Keyword]:
    if source is not target or _evoker_mana_count(source) < 6:
        return []
    return [Keyword.RUSH, Keyword.REAWAKEN]


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【召喚時】\n自分の種族「エヴォーカー」を持つマナがある場合、自分はカードを1枚引く。\n"
        "【常時】\n自分の種族「エヴォーカー」を持つマナが3つ以上ある場合、このミニオンをBP+200/DP+1する。\n"
        "【常時】\n自分の種族「エヴォーカー」を持つマナが6つ以上ある場合、このミニオンは[襲撃]と[再起]を持つ。"
    )
    card.keywords = [kw for kw in card.keywords if kw not in (Keyword.RUSH, Keyword.REAWAKEN)]
    card.aura = _self_evoker_stat_aura
    card.keyword_aura = _self_evoker_keyword_aura
    card.effects.append(build_effect(
        "draw_cards",
        EffectTiming.ON_SUMMON,
        condition=_own_summon_with_evoker,
        amount=1,
        official_effect="自分の種族「エヴォーカー」を持つマナがある場合、自分はカードを1枚引く。",
        official_timing="召喚時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
