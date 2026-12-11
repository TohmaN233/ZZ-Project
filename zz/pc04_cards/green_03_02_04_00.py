from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_03_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _search_expensive_field_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    owner = source.owner
    selected = engine.select_target(owner, "deck_card", 0, 1, source=source)
    if selected:
        candidate = selected[0]
        owner.deck.remove(candidate)
        engine.reveal_card(owner, candidate, "deck_search")
        engine.add_to_hand(owner, candidate, from_area=AreaType.DECK)
    engine.rng.shuffle(owner.deck)
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.deck_buildable = False
    card.effects.append(EffectSpec(
        EffectTiming.ON_CAST_MAGIC,
        _search_expensive_field_minion,
        condition=_self_cast,
        target_kind="deck_card",
        min_targets=0,
        max_targets=1,
        optional=True,
        params={
            "card_type": CardType.F_MINION,
            "colors_any": (Color.GREEN, Color.COLORLESS),
            "min_cost": 7,
            "exclude_tokens": True,
        },
        official_effect=(
            "デッキから緑または無色のコスト7以上のフィールド・ミニオンカード1枚を公開して手札に加え、"
            "デッキをシャッフルする。このカードを除外する。"
        ),
        official_timing="メイン",
    ))
    return card
