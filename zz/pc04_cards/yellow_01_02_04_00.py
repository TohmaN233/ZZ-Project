from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_01_02_04_00"
ENTRY2_ID = "yellow_02_02_04_01"
OUTSIDE_CARD_IDS = (ENTRY2_ID,)


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _look_top_three_and_add_entry2(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} deck search requires an Engine")
    owner = source.owner
    window = list(owner.deck[:3])
    selected = engine.select_target(owner, "top3_card", 1, 1, source=source)
    chosen = selected[0] if selected else None
    if chosen is not None:
        if chosen not in window:
            raise RuntimeError(f"{CARD_ID} selected a card outside its top-three window")
        owner.deck.remove(chosen)
        engine.reveal_card(owner, chosen, "deck_search")
        engine.add_to_hand(owner, chosen, from_area=AreaType.DECK)
    remaining = [card for card in window if card is not chosen and card in owner.deck]
    for card in remaining:
        owner.deck.remove(card)
    engine.rng.shuffle(remaining)
    owner.deck.extend(remaining)
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(owner, ENTRY2_ID)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。\n"
        "【メイン】\n"
        "自分のデッキを上から3枚見て、その中の黄のミニオンカード1枚を公開して手札に加える。"
        "残りをランダムにデッキの下に戻す。その後、このカードを除外して"
        "「オリアナの第2魔法：リリース」1枚を手札に加える。"
    )
    card.effects.append(
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_look_top_three_and_add_entry2,
            condition=_self_cast,
            target_kind="top3_card",
            min_targets=1,
            max_targets=1,
            params={
                "card_types": [CardType.F_MINION, CardType.B_MINION],
                "color": Color.YELLOW,
            },
            official_effect=(
                "自分のデッキを上から3枚見て、その中の黄のミニオンカード1枚を公開して手札に加える。"
                "残りをランダムにデッキの下に戻す。その後、このカードを除外して"
                "「オリアナの第2魔法：リリース」1枚を手札に加える。"
            ),
            official_timing="メイン",
        )
    )
    return card
