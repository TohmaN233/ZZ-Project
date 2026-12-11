from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_05_01_04_01"
ZODIAC_RACE = "光導"


def _own_turn_damage(source: CardInstance, state: Any, ctx: Context) -> bool:
    return ctx.source is source and state.active is source.owner


def _own_turn_in_field(source: CardInstance, state: Any, _ctx: Context) -> bool:
    return source.area is AreaType.FIELD and state.active is source.owner


def _no_op(_source: CardInstance, _state: Any, _ctx: Context) -> None:
    return None


def _look_top_three_and_put_field_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    owner = source.owner
    top = list(owner.deck[:3])
    selected = engine.select_target(
        owner,
        "top3_field_minion",
        1,
        1,
        filter_fn=lambda target: target in top and ZODIAC_RACE in target.card.race_jp.split("|"),
        source=source,
    ) if top else []
    chosen = selected[0] if selected else None
    if chosen is not None:
        put_on_field = getattr(engine, "put_field_minion_from_deck", None)
        if put_on_field is None:
            raise RuntimeError("Engine.put_field_minion_from_deck is required for Lilia's deck effect")
        put_on_field(owner, chosen, source=source, rested=False)
    rest = [card for card in top if card is not chosen]
    for card in rest:
        if card in owner.deck:
            owner.deck.remove(card)
    engine.rng.shuffle(rest)
    for card in rest:
        card.area = AreaType.DECK
        owner.deck.append(card)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【自分のターン】\nこのミニオンがダメージを与えるたび、自分のデッキを上から3枚見て、"
        "その中の種族「光導」を持つフィールド・ミニオンカード1枚を出す。"
        "残りをランダムにデッキの下に戻す。\n"
        "【自分のターン】\n自分の無色マナでフィールド・ミニオンカードのコストを支払う場合、"
        "全ての色のマナとして支払うことができる。"
    )
    card.ability_en = (
        "[On Your Turn] Whenever this Minion deals damage, look at the top three cards of your Deck and select one "
        "Field Minion belonging to the Zodiac Deity class to enter your Field. Put the rest back on the bottom of your Deck in random order.\n"
        "[On Your Turn] When using Neutral Mana to pay the cost for a Field Minion, you can use those Mana as any color."
    )
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_DAMAGE_PLAYER,
            fn=_look_top_three_and_put_field_minion,
            condition=_own_turn_damage,
            target_kind="top3_field_minion",
            min_targets=1,
            max_targets=1,
            params={"race": ZODIAC_RACE, "top_n": 3, "put_into_field_without_summon": True,
                    "puts_targets_on_field": True, "field_entry_source_area": "deck"},
            official_effect=(
                "このミニオンがダメージを与えるたび、自分のデッキを上から3枚見て、その中の種族「光導」を持つ"
                "フィールド・ミニオンカード1枚を出す。残りをランダムにデッキの下に戻す。"
            ),
            official_timing="自分のターン",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_DAMAGE_FORCE,
            fn=_look_top_three_and_put_field_minion,
            condition=_own_turn_damage,
            target_kind="top3_field_minion",
            min_targets=1,
            max_targets=1,
            params={"race": ZODIAC_RACE, "top_n": 3, "put_into_field_without_summon": True,
                    "puts_targets_on_field": True, "field_entry_source_area": "deck"},
            official_effect=(
                "このミニオンがダメージを与えるたび、自分のデッキを上から3枚見て、その中の種族「光導」を持つ"
                "フィールド・ミニオンカード1枚を出す。残りをランダムにデッキの下に戻す。"
            ),
            official_timing="自分のターン",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.CONTINUOUS,
            fn=_no_op,
            condition=_own_turn_in_field,
            active_areas=(AreaType.FIELD,),
            params={"neutral_mana_any_color_for_field_minion_cost": True},
            official_effect=(
                "自分の無色マナでフィールド・ミニオンカードのコストを支払う場合、全ての色のマナとして支払うことができる。"
            ),
            official_timing="自分のターン",
        ),
    ))
    return card
