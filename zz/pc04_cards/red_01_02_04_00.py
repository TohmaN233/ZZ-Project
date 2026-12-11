from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_01_02_04_00"
TOKEN_ID = "red_01_04_00_00"
ENTRY2_ID = "red_03_02_04_04"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _banish_and_add_entry2(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} chain effect requires an Engine")
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, ENTRY2_ID)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。\n【メイン】\n"
        "「S・ゴレイム・トークン」1体をレスト状態で出す。その後、このカードを除外して"
        "「マッドの第2魔法：レプリカ」1枚を手札に加える。"
    )
    card.ability_en = (
        "This card belongs to the Arcana class.\n[Main]\n"
        "Create one S-Golem Token in the Rested State. Then banish this card and add one of Mad's Spells, "
        "Entry 2: Replica to your hand."
    )
    card.effects.extend((
        build_effect(
            "create_tokens",
            EffectTiming.ON_CAST_MAGIC,
            condition=_self_cast,
            amount=1,
            token_id=TOKEN_ID,
            name_jp="S・ゴレイム・トークン",
            color=Color.RED,
            cost=1,
            bp=100,
            dp=1,
            race_jp="ゴレイム",
            rested=True,
            official_effect="「S・ゴレイム・トークン」1体をレスト状態で出す。",
            official_timing="メイン",
            active_areas=(AreaType.RESOLVING,),
        ),
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _banish_and_add_entry2,
            condition=_self_cast,
            params={"obtained_from_outside": ENTRY2_ID},
            official_effect="このカードを除外して「マッドの第2魔法：レプリカ」1枚を手札に加える。",
            official_timing="メイン",
            active_areas=(AreaType.RESOLVING,),
        ),
    ))
    return card
