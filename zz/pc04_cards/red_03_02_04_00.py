from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_03_02_04_00"
ENTRY3_ID = "red_05_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _banish_and_add_burning(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} outside-card effect requires an Engine")
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, ENTRY3_ID)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.effects.extend((
        build_effect(
            "stat_modifier",
            EffectTiming.ON_CAST_MAGIC,
            condition=_self_cast,
            target_kind="enemy_minion",
            min_targets=2,
            max_targets=2,
            bp_delta=-200,
            duration="turn",
            official_effect="相手のミニオン2体にBP-200を付与する。",
            official_timing="メイン",
        ),
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _banish_and_add_burning,
            condition=_self_cast,
            params={"obtained_from_outside": ENTRY3_ID},
            official_effect=(
                "その後、このカードを除外して「ケネスの第3魔法：バーニング」1枚を手札に加える。"
            ),
            official_timing="メイン",
        ),
    ))
    return card
