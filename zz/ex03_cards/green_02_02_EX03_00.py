from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row
from zz.ex03_helpers import require_engine


CARD_ID = "green_02_02_EX03_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _rest_and_lock(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    targets = engine.select_target(source.owner, "enemy_minion_or_force", 1, 1, source=source)
    for target in targets:
        engine.rest_target(target)
        engine.prevent_activation_until_next_standby_end(target)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _rest_and_lock,
            condition=_self_cast,
            target_kind="enemy_minion_or_force",
            min_targets=1,
            max_targets=1,
            params={"protection_operation": "rest"},
            official_effect="相手のミニオン1体か相手のフォース1つをレストする。それは次のスタンバイフェイズ終了時までアクティブにならない。",
            official_timing="メイン／フラッシュ",
        )
    )
    return card
