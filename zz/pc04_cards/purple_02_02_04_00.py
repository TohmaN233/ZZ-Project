from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_02_02_04_00"
ENTRY3 = "purple_05_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _banish_and_add_entry3(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} chain effect requires an Engine")
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, ENTRY3)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。\n【メイン】\n"
        "相手のミニオン1体にBP-400を付与する。その後、このカードを除外して"
        "「シャドーの第3魔法：デスボール」1枚を手札に加える。"
    )
    card.effects.extend((
        build_effect(
            "stat_modifier",
            EffectTiming.ON_CAST_MAGIC,
            condition=_self_cast,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            bp_delta=-400,
            duration="turn",
            official_effect="相手のミニオン1体にBP-400を付与する。",
            official_timing="メイン",
        ),
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _banish_and_add_entry3,
            condition=_self_cast,
            official_effect=(
                "このカードを除外して「シャドーの第3魔法：デスボール」1枚を手札に加える。"
            ),
            official_timing="メイン",
        ),
    ))
    return card
