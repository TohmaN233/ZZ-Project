from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming, build_effect
from zz.enums import AreaType, Color, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_07_01_04_02"
ABILITY_JP = (
    "コスト軽減：紫\n【召喚時】＆【アタック時】自分のトラッシュにある、"
    "[奪命]を持つフィールド・ミニオンカード1枚を出す。"
)
ABILITY_EN = (
    "Cost Reduction: Purple\n[When Summoned] & [When Attacking] Put one Field Minion card with Death Blow "
    "from your Trash onto the Field."
)


def _self_event(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _purple_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or state.engine is None:
        return 0
    return -state.engine.pc04_cost_reduction(source.owner, {Color.PURPLE})


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    card.ability_en = ABILITY_EN
    card.cost_aura = _purple_cost_reduction
    card.effects.extend(
        build_effect(
            "summon_from_trash",
            timing,
            condition=_self_event,
            target_kind="trash_field_minion",
            required_keyword=Keyword.DEATH_BLOW,
            official_effect="自分のトラッシュにある、［奪命］を持つフィールド・ミニオンカード1枚を出す。",
            active_areas=(AreaType.FIELD,),
        )
        for timing in (EffectTiming.ON_SUMMON, EffectTiming.ON_ATTACK)
    )
    return card
