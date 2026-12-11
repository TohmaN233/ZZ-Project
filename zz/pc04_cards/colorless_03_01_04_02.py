from __future__ import annotations

from typing import Any

from zz.effects import build_effect, EffectTiming
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_03_01_04_02"
RAT_RACE = "ラット"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【召喚時】\n自分はデッキの中から種族「ラット」を持つミニオンカード1枚を"
        "公開して手札に加えることができる。その後、自分のデッキをシャッフルする。"
    )
    card.effects.append(build_effect(
        "search_deck_to_hand",
        EffectTiming.ON_SUMMON,
        condition=_self_summoned,
        target_kind="deck_minion",
        race=RAT_RACE,
        optional=True,
        official_effect=(
            "自分はデッキの中から種族「ラット」を持つミニオンカード1枚を"
            "公開して手札に加えることができる。その後、自分のデッキをシャッフルする。"
        ),
        official_timing="召喚時",
    ))
    return card
