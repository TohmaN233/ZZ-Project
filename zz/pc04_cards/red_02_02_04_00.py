from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_02_02_04_00"
RACES = ("カードバトラー", "ドラゴン", "光導")
MINION_TYPES = (CardType.B_MINION, CardType.F_MINION)
COLORLESS_NONMINION_MANA = "ally_colorless_nonminion_mana"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _qualifies_for_hand(card: CardInstance) -> bool:
    return (
        card.card.type in MINION_TYPES
        and any(race in card.card.race_jp.split("|") for race in RACES)
    )


def _look_top_four_and_convert_core(
    source: CardInstance,
    state: Any,
    _ctx: Context,
) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    owner = source.owner
    window = list(owner.deck[:4])
    matching = [candidate for candidate in window if _qualifies_for_hand(candidate)]
    chosen = []
    if matching:
        chosen = engine.select_target(
            owner,
            "top4_card",
            len(matching),
            len(matching),
            filter_fn=lambda candidate: (
                candidate in window and _qualifies_for_hand(candidate)
            ),
            source=source,
        )
    chosen_ids = {candidate.iid for candidate in chosen}
    for candidate in chosen:
        if candidate not in window or not _qualifies_for_hand(candidate):
            raise RuntimeError(f"{CARD_ID} selected a card outside its matching top-four window")
        owner.deck.remove(candidate)
        engine.reveal_card(owner, candidate, "starry_draw")
        engine.add_to_hand(owner, candidate, from_area=AreaType.DECK)
    remaining = [
        candidate for candidate in window
        if candidate.iid not in chosen_ids and candidate in owner.deck
    ]
    for candidate in remaining:
        owner.deck.remove(candidate)
    engine.rng.shuffle(remaining)
    owner.deck.extend(remaining)

    targets = engine.select_target(
        owner,
        COLORLESS_NONMINION_MANA,
        1,
        1,
        source=source,
    )
    if targets:
        engine.convert_mana_to_core(owner, targets[0], source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_en = (
        "[Main]\nLook at the top four cards of your Deck. Reveal all Minion cards "
        "belonging to the Card Battler, Dragon, or Zodiac Deity classes among them "
        "to your opponent and add them to your hand. Put the rest on the bottom of "
        "your Deck in random order. Then, change one of your colorless Mana that is "
        "not a Minion card into a Core."
    )
    card.effects.append(EffectSpec(
        EffectTiming.ON_CAST_MAGIC,
        _look_top_four_and_convert_core,
        condition=_self_cast,
        target_kind="top4_card",
        min_targets=4,
        max_targets=4,
        params={
            "card_types": MINION_TYPES,
            "races_any": RACES,
            "followup_target_kind": COLORLESS_NONMINION_MANA,
            "followup_max_targets": 1,
        },
        official_effect=(
            "自分のデッキを上から4枚見て、その中の種族「カードバトラー」または「ドラゴン」"
            "または「光導」を持つミニオンカード全てを公開して手札に加える。"
            "残りをランダムにデッキの下に戻す。その後、自分のミニオンカードでない無色マナ1つを"
            "「コア」に変更する。"
        ),
        official_timing="メイン",
    ))
    return card
