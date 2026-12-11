from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_06_01_04_00"
BRAVE_RACE = "ブレイヴ"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _self_blessed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _draw_when_blessed(source: CardInstance, state: Any, _ctx: Context) -> None:
    if state.engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    state.engine.draw(source.owner, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【召喚時】\n自分はデッキの中から種族「ブレイヴ」を持つベース・ミニオンカード1枚を、"
        "ベースに置くことができる。その後、自分のデッキをシャッフルする。\n"
        "【加護時】\n自分はカードを1枚引く。"
    )
    card.ability_en = (
        "[When Summoned] You may search your Deck for one Base Minion belonging to the Brave class and place it in your Base. "
        "Then shuffle your Deck.\n[When Boosted] Draw one card."
    )
    card.race_jp = "BS|ドラゴン"
    card.effects.extend((
        build_effect(
            "place_base_from_deck",
            EffectTiming.ON_SUMMON,
            condition=_self_summoned,
            target_kind="deck_base_minion",
            min_targets=0,
            max_targets=1,
            optional=True,
            race=BRAVE_RACE,
            official_effect=(
                "デッキから種族「ブレイヴ」を持つベース・ミニオンカード1枚をベースに置くことができる。その後、デッキをシャッフルする。"
            ),
            official_timing="召喚時",
        ),
        EffectSpec(
            timing=EffectTiming.ON_BLESS,
            fn=_draw_when_blessed,
            condition=_self_blessed,
            official_effect="カードを1枚引く",
            official_timing="加護時",
        ),
    ))
    return card
