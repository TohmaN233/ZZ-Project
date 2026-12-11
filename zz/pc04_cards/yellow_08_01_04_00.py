from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_08_01_04_00"


def _yellow_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or target.area is not AreaType.HAND:
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} cost reduction requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.YELLOW})


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _inspect_and_resolve_top_card(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} deck effect requires an Engine")
    owner = source.owner
    if not owner.deck:
        return
    selected = engine.select_target(owner, "top1_card", 1, 1, source=source)
    if selected:
        engine.summon_from_deck(owner, selected[0])
    else:
        owner.deck.append(owner.deck.pop(0))


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "コスト軽減：黄\n"
        "【召喚時】\n"
        "自分のデッキを上から1枚見て、種族「光導」を持つフィールド・ミニオンカードの場合、"
        "フィールドに出す。それ以外の場合、デッキの下に戻す。"
    )
    card.ability_en = (
        "Cost Reduction: Yellow\n"
        "[When Summoned]\n"
        "Look at the top card of your deck, and if it is a Field Minion card belonging to the "
        "Zodiac Deity class, it enters the field. In any other case, place the card on the bottom "
        "of your deck."
    )
    card.cost_aura = _yellow_cost_reduction
    card.effects.append(
        EffectSpec(
            timing=EffectTiming.ON_SUMMON,
            fn=_inspect_and_resolve_top_card,
            condition=_self_summoned,
            target_kind="top1_card",
            min_targets=1,
            max_targets=1,
            params={"card_type": CardType.F_MINION, "race": "光導",
                    "puts_targets_on_field": True, "field_entry_source_area": "deck"},
            official_effect=(
                "自分のデッキを上から1枚見て、種族「光導」を持つフィールド・ミニオンカードの場合、"
                "フィールドに出す。それ以外の場合、デッキの下に戻す。"
            ),
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
