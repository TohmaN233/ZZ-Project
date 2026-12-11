from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_00_01_04_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _red_base_minion(card: CardInstance, engine: Any) -> bool:
    return card.card.type is CardType.B_MINION and engine._card_color(card.card) is Color.RED


def _look_at_top_three(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} summon effect requires an Engine")
    owner = source.owner
    window = list(owner.deck[:3])
    selected = engine.select_target(
        owner,
        "top3_card",
        1,
        1,
        filter_fn=lambda candidate: _red_base_minion(candidate, engine),
        source=source,
    )
    chosen = selected[0] if selected else None
    if chosen is not None:
        if chosen not in window or not _red_base_minion(chosen, engine):
            raise RuntimeError(f"{CARD_ID} selected a card outside the Red Base Minion top-three window")
        owner.deck.remove(chosen)
        engine.reveal_card(owner, chosen, "top_cards")
        engine.add_to_hand(owner, chosen, from_area=AreaType.DECK)
    remaining = [card for card in window if card is not chosen and card in owner.deck]
    for card in remaining:
        owner.deck.remove(card)
    engine.rng.shuffle(remaining)
    owner.deck.extend(remaining)


def _cannot_move_on_owner_turn(source: CardInstance, target: CardInstance, action: str, state: Any) -> bool:
    return (
        source is target
        and source.area is AreaType.FIELD
        and state.active is source.owner
        and action == "move"
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【召喚時】\n自分のデッキを上から3枚見て、その中の赤のベース・ミニオンカード1枚を公開して手札に加える。"
        "残りをランダムにデッキの下に戻す。\n【自分のターン】\nこのミニオンは移動できない。"
    )
    card.ability_en = (
        "[When Summoned]\nLook at the top three cards of your Deck. Reveal one Red Base Minion card among them "
        "and add it to your hand. Randomly put the rest on the bottom of your Deck.\n"
        "[On Your Turn]\nThis Minion cannot move."
    )
    card.race_jp = "BS"
    card.action_restriction = _cannot_move_on_owner_turn
    card.effects.append(EffectSpec(
        EffectTiming.ON_SUMMON,
        _look_at_top_three,
        condition=_self_summoned,
        target_kind="top3_card",
        min_targets=1,
        max_targets=1,
        params={"card_types": (CardType.B_MINION,), "colors_any": (Color.RED,)},
        official_effect=(
            "自分のデッキを上から3枚見て、その中の赤のベース・ミニオンカード1枚を公開して手札に加える。"
            "残りをランダムにデッキの下に戻す。"
        ),
        official_timing="召喚時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
