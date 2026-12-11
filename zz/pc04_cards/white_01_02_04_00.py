from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_01_02_04_00"
ENTRY2_ID = "white_03_02_04_05"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _heal_one_force(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "ally_force", 1, 1, source=source)
    if targets:
        engine.heal_target(targets[0], 1)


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
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_heal_one_force,
            condition=_self_cast,
            target_kind="ally_force",
            min_targets=1,
            max_targets=1,
            official_effect="自分のフォース1つを1回復する。",
            official_timing="メイン",
        ),
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_banish_and_add_entry2,
            condition=_self_cast,
            official_effect="このカードを除外して「ロイドの第2魔法：リフレッシュライト」1枚を手札に加える。",
            official_timing="メイン",
        ),
    ))
    return card
