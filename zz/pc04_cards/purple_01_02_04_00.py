from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_01_02_04_00"
ENTRY2 = "purple_03_02_04_01"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _discard_top_field_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} deck-look effect requires an Engine")
    owner = source.owner
    window = list(owner.deck[:3])
    selected = engine.select_target(owner, "top3_card", 1, 1, source=source)
    chosen = selected[0] if selected else None
    if chosen is not None:
        if chosen not in window or chosen.card.type is not CardType.F_MINION:
            raise RuntimeError(f"{CARD_ID} selection violated the top-three Field Minion rule")
        discarded = engine.discard_deck_matching(
            owner,
            source=source,
            predicate=lambda card: card is chosen,
        )
        if discarded != [chosen]:
            raise RuntimeError(f"{CARD_ID} selected card left the deck before discard")
    remaining = [card for card in window if card is not chosen and card in owner.deck]
    for card in remaining:
        owner.deck.remove(card)
    engine.rng.shuffle(remaining)
    owner.deck.extend(remaining)


def _banish_and_add_entry2(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} chain effect requires an Engine")
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, ENTRY2)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。\n【メイン】\n"
        "自分のデッキを上から3枚見て、その中のフィールド・ミニオンカード1枚を破棄する。"
        "残りをランダムにデッキの下に戻す。その後、このカードを除外して"
        "「スカルの第2魔法：サクリファイス」1枚を手札に加える。"
    )
    card.effects.extend((
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _discard_top_field_minion,
            condition=_self_cast,
            target_kind="top3_card",
            min_targets=1,
            max_targets=1,
            params={"card_type": CardType.F_MINION, "announcement_group": "charge"},
            official_effect=(
                "自分のデッキを上から3枚見て、その中のフィールド・ミニオンカード1枚を破棄する。"
                "残りをランダムにデッキの下に戻す。"
            ),
            official_timing="メイン",
            active_areas=(AreaType.RESOLVING,),
        ),
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _banish_and_add_entry2,
            condition=_self_cast,
            params={"announcement_group": "charge"},
            official_effect=(
                "このカードを除外して「スカルの第2魔法：サクリファイス」1枚を手札に加える。"
            ),
            official_timing="メイン",
            active_areas=(AreaType.RESOLVING,),
        ),
    ))
    return card
