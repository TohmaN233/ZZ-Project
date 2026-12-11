from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_04_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _weaken_and_lock(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if not targets:
        return
    target = targets[0]
    engine.modify_stat(target, bp_delta=-300, duration="permanent")
    engine.apply_status_flag(target, "pc02r:cannot_attack_player", "debuff")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _weaken_and_lock,
            condition=_self_cast,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            official_effect="相手のミニオン1体のBPを-300し、プレイヤーにアタックできなくする。",
            official_timing="メイン／フラッシュ",
        )
    )
    return card
