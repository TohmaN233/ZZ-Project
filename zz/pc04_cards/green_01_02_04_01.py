from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_01_02_04_01"
ENTRY2 = "green_02_02_04_01"
JACK_BASE = "green_00_00_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _banish_and_add_next(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, ENTRY2)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.deck_buildable = False
    card.effects.extend((
        build_effect(
            "search_deck_to_hand",
            EffectTiming.ON_CAST_MAGIC,
            condition=_self_cast,
            target_kind="deck_base_minion",
            optional=True,
            card_type=CardType.B_MINION,
            color=Color.GREEN,
            exclude_card_id=JACK_BASE,
            official_effect="デッキから緑のベース・ミニオンカード1枚を公開して手札に加え、デッキをシャッフルする。",
            official_timing="メイン",
        ),
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _banish_and_add_next,
            condition=_self_cast,
            official_effect="このカードを除外し、「ジャックの第2魔法：ミスト」1枚を手札に加える。",
            official_timing="メイン",
        ),
    ))
    return card
