from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_03_02_04_03"
ABILITY_JP = "【メイン】／【フラッシュ】\n相手のコスト7以下のミニオン1体にBP-400を付与する。"
ABILITY_EN = "[Main] / [Flash]\nGive -400 BP to one of your opponent's Minions with a cost of 7 or less."


def _reduce_enemy_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if targets:
        engine.modify_stat(targets[0], bp_delta=-400, duration="turn")


def _effect(timing: EffectTiming) -> EffectSpec:
    return EffectSpec(
        timing,
        _reduce_enemy_minion,
        target_kind="enemy_minion",
        min_targets=1,
        max_targets=1,
        params={"max_cost": 7},
        official_effect=ABILITY_JP,
        official_timing="メイン／フラッシュ",
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    card.ability_en = ABILITY_EN
    card.main_timing_ok = True
    card.flash_timing_ok = True
    card.effects.extend([_effect(EffectTiming.ON_CAST_MAGIC), _effect(EffectTiming.FLASH_ACTIVATED)])
    return card
