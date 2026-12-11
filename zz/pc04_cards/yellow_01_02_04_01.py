from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_01_02_04_01"
ENTRY2_ID = "yellow_02_02_04_02"
OUTSIDE_CARD_IDS = (ENTRY2_ID,)


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _activate_low_cost_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} activation requires an Engine")
    targets = engine.select_target(source.owner, "ally_minion", 1, 1, source=source)
    if targets:
        engine.refresh_target(targets[0])


def _banish_and_add_entry2(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, ENTRY2_ID)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。\n"
        "【メイン】\n"
        "自分のコスト3以下のミニオン1体をアクティブにする。その後、このカードを除外して"
        "「ハライの第2魔法：エアーロック」1枚を手札に加える。"
    )
    card.ability_en = (
        "This card is part of the Arcana class.\n"
        "[Main]\n"
        "Select one of your Minions with a cost of 3 or lower to enter the Active State. "
        "Then, banish this card and add one \"Harai's Spells, Entry 2: Air Lock\" to your hand."
    )
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_activate_low_cost_minion,
            condition=_self_cast,
            target_kind="ally_minion",
            min_targets=1,
            max_targets=1,
            params={"max_cost": 3, "only_rested": True},
            official_effect="自分のコスト3以下のミニオン1体をアクティブにする。",
            official_timing="メイン",
        ),
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_banish_and_add_entry2,
            condition=_self_cast,
            official_effect="このカードを除外して「ハライの第2魔法：エアーロック」1枚を手札に加える。",
            official_timing="メイン",
        ),
    ))
    return card
