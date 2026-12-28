from __future__ import annotations

from copy import copy
from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import card_color
from zz.pc01 import _card_from_row


CARD_ID = "yellow_03_01_EX04_01"
OFFICIAL = (
    "自分のデッキを上から3枚見て、その中の黄のフィールド・ミニオンカード1枚を公開して手札に加える。"
    "残りをランダムにデッキの下に戻す。手札に加えたカードが種族「仮面」を持つ場合、"
    "このターン中、そのカードのフリーコストを3減らす。"
)


def _self_summoned(source, _state, ctx) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD and source in source.owner.field


def _is_yellow_field(card) -> bool:
    return card.type is CardType.F_MINION and card_color(card) is Color.YELLOW


def _discount_added_card(engine, picked, state) -> None:
    marker = f"turn:{state.turn}:ex04_ikazuchi_free_minus_3"
    picked.flags.add(marker)
    cloned = copy(picked.card)
    cloned.keywords = list(picked.card.keywords)
    cloned.effects = list(picked.card.effects)
    original = picked.card.cost_aura

    def aura(source, target, aura_state, *, _original=original, _marker=marker):
        base = _original(source, target, aura_state) if _original is not None else 0
        if not isinstance(base, int):
            base = 0
        # The hand aura belongs to this instance. A simulation shares its card
        # definition but has its own instance, unlike a captured live object.
        if source is target and _marker in target.flags:
            return base - 3
        return base

    cloned.cost_aura = aura
    picked.card = cloned

    def expire(card=picked, flag=marker) -> None:
        card.flags.discard(flag)

    engine.schedule_turn_end_effect(picked.owner, expire)


def _look_three(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    owner = source.owner
    window = list(owner.deck[:3])
    chosen = engine.select_target(owner, "top3_card", 0, 1, source=source)
    picked = chosen[0] if chosen and chosen[0] in window and chosen[0] in owner.deck else None
    if picked is not None and not _is_yellow_field(picked.card):
        picked = None
    if picked is not None:
        owner.deck.remove(picked)
        engine.reveal_card(owner, picked, "deck_search")
        added = engine.add_to_hand(owner, picked, from_area=AreaType.DECK)
        if added and "仮面" in (picked.card.race_jp or "").split("|"):
            _discount_added_card(engine, picked, state)
    remaining = [card for card in window if card is not picked and card in owner.deck]
    for card in remaining:
        owner.deck.remove(card)
    engine.rng.shuffle(remaining)
    owner.deck.extend(remaining)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _look_three,
            condition=_self_summoned,
            target_kind="top3_card",
            min_targets=1,
            max_targets=1,
            params={
                "self_event_only": True,
                "color": Color.YELLOW,
                "card_type": CardType.F_MINION,
            },
            official_effect=OFFICIAL,
            official_timing="召喚時",
        )
    )
    return card
