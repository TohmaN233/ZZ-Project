from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_00_00_04_05"


def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.BASE


def _convert_mana_to_core(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} placement requires an Engine")
    targets = engine.select_target(source.owner, "ally_colorless_nonminion_mana", 1, 1, source=source)
    if targets:
        engine.convert_mana_to_core(source.owner, targets[0], source=source)


def _is_bs_or_demon_minion(target: CardInstance) -> bool:
    return (
        target.card.type in (CardType.F_MINION, CardType.B_MINION)
        and any(race in target.card.race_jp.split("|") for race in ("BS", "デーモン"))
    )


def _discard_one_from_top_three(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} placement requires an Engine")
    owner = source.owner
    window = list(owner.deck[:3])
    chosen = engine.select_target(
        owner,
        "top3_card",
        1,
        1,
        filter_fn=_is_bs_or_demon_minion,
        source=source,
    )
    selected = chosen[0] if chosen else None
    if selected is not None:
        engine.discard_deck_matching(owner, source=source, predicate=lambda candidate: candidate is selected)
    remaining = [card for card in window if card is not selected and card in owner.deck]
    for card in remaining:
        owner.deck.remove(card)
    engine.rng.shuffle(remaining)
    owner.deck.extend(remaining)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "《ベース》\n【配置時】\n"
        "自分のミニオンカードでない無色マナ1つを「コア」に変更する。その後、自分のデッキを上から3枚見て、"
        "その中の種族「BS」または「デーモン」を持つミニオンカード1枚を破棄する。残りをランダムにデッキの下に戻す。\n"
        "《ベース》\nこのマナは移動できない。"
    )
    card.ability_en = (
        "<Base> [When Placed] Change one of your colorless Mana that is not a Minion card into a Core. "
        "Then look at the top three cards of your Deck and discard one Minion card belonging to the BS or Demon class. "
        "Put the rest on the bottom of your Deck in random order.\n<Base>\nThis Mana cannot move."
    )
    card.cannot_move = True
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_PLACE_BASE,
            fn=_convert_mana_to_core,
            condition=_self_placed,
            target_kind="ally_colorless_nonminion_mana",
            min_targets=1,
            max_targets=1,
            official_effect="自分のミニオンカードでない無色マナ1つを「コア」に変更する。",
            official_timing="配置時",
            active_areas=(AreaType.BASE,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_PLACE_BASE,
            fn=_discard_one_from_top_three,
            condition=_self_placed,
            target_kind="top3_card",
            min_targets=1,
            max_targets=1,
            params={
                "card_types": (CardType.F_MINION, CardType.B_MINION),
                "races_any": ("BS", "デーモン"),
            },
            official_effect=(
                "自分のデッキを上から3枚見て、その中の種族「BS」または「デーモン」を持つミニオンカード1枚を破棄する。"
                "残りをランダムにデッキの下に戻す。"
            ),
            official_timing="配置時",
            active_areas=(AreaType.BASE,),
        ),
    ))
    return card
