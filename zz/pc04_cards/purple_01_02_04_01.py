from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_01_02_04_01"
ENTRY2 = "purple_02_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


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
        "自分のミニオン1体に［奪命］を与える。その後、このカードを除外して"
        "「シャドーの第2魔法：ブラックライトニング」1枚を手札に加える。"
    )
    card.effects.extend((
        build_effect(
            "grant_keyword",
            EffectTiming.ON_CAST_MAGIC,
            condition=_self_cast,
            target_kind="ally_minion",
            min_targets=1,
            max_targets=1,
            keyword=Keyword.DEATH_BLOW,
            duration="turn",
            official_effect="自分のミニオン1体に［奪命］を与える。",
            official_timing="メイン",
        ),
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _banish_and_add_entry2,
            condition=_self_cast,
            official_effect=(
                "このカードを除外して「シャドーの第2魔法：ブラックライトニング」1枚を手札に加える。"
            ),
            official_timing="メイン",
        ),
    ))
    return card
