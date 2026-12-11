from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_03_01_04_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _self_blessed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    mana = ctx.target
    return (
        ctx.source is source
        and isinstance(mana, CardInstance)
        and mana.area is AreaType.BLESSING
        and mana in source.blessings
    )


def _look_top_three(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    owner = source.owner
    top = list(owner.deck[:3])
    chosen = engine.select_target(owner, "top3_field_minion", 1, 1, source=source) if top else []
    selected = chosen[0] if chosen else None
    if selected is not None:
        owner.deck.remove(selected)
        engine.reveal_card(owner, selected, "deck_search")
        engine.add_to_hand(owner, selected, from_area=AreaType.DECK)
    remaining = [card for card in top if card is not selected and card in owner.deck]
    for card in remaining:
        owner.deck.remove(card)
    engine.rng.shuffle(remaining)
    owner.deck.extend(remaining)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    for timing, condition, label in (
        (EffectTiming.ON_SUMMON, _self_summoned, "召喚時"),
        (EffectTiming.ON_BLESS, _self_blessed, "加護時"),
    ):
        card.effects.append(EffectSpec(
            timing,
            _look_top_three,
            condition=condition,
            target_kind="top3_field_minion",
            min_targets=1,
            max_targets=1,
            params={"top_n": 3, "card_type": CardType.F_MINION, "color": Color.GREEN, "min_cost": 5, "exclude_tokens": True},
            official_effect="デッキの上から3枚を見て、その中の緑のコスト5以上のフィールド・ミニオンカード1枚を公開して手札に加え、残りをランダムにデッキの下に戻す。",
            official_timing=label,
            active_areas=(AreaType.FIELD,),
        ))
    return card
