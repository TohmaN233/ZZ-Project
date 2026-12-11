from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_03_02_04_03"
ENTRY_3_ID = "white_03_02_04_04"
OUTSIDE_CARD_IDS = (ENTRY_3_ID,)


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _add_entry3_and_banish(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.add_card_from_outside_to_hand(source.owner, ENTRY_3_ID)
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。\n【メイン】\n"
        "自分の白のミニオン全てにBP+200を付与する。その後、このカードを除外して"
        "「シルの第3魔法：フリーズ」1枚を手札に加える。"
    )
    card.effects.extend((
        build_effect(
            "stat_modifier_all",
            EffectTiming.ON_CAST_MAGIC,
            condition=_self_cast,
            target_kind="ally_minion",
            color=Color.WHITE,
            bp_delta=200,
            duration="turn",
            official_effect="自分の白のミニオン全てにBP+200を付与する。",
            official_timing="メイン",
        ),
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_add_entry3_and_banish,
            condition=_self_cast,
            params={"outside_card_ids": [ENTRY_3_ID]},
            official_effect="このカードを除外して「シルの第3魔法：フリーズ」1枚を手札に加える。",
            official_timing="メイン",
        ),
    ))
    return card
