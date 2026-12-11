from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_01_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _has_own_beast(source: CardInstance) -> bool:
    return any(
        target.area is AreaType.FIELD
        and target.card.type is CardType.F_MINION
        and "ビースト" in target.card.race_jp.split("|")
        for target in source.owner.field
    )


def _rest_target_and_force_block(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(
        source.owner, "enemy_minion", 1, 1,
        filter_fn=lambda target: bool(target.rested),
        source=source,
    )
    if not targets:
        return
    target = targets[0]
    engine.modify_stat(target, bp_delta=-300, duration="permanent")
    if _has_own_beast(source):
        engine.refresh_target(target)
        engine.apply_status_flag(target, "turn:must_block", "debuff")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(EffectSpec(
        EffectTiming.ON_CAST_MAGIC,
        _rest_target_and_force_block,
        condition=_self_cast,
        target_kind="enemy_minion",
        params={"only_rested": True},
        official_effect=(
            "相手のレスト状態のミニオン1体にBP-300を付与する。自分のフィールドに種族「ビースト」のミニオンがいる場合、"
            "さらにそのミニオンをアクティブにして、このターン中必ずブロックさせる。"
        ),
        official_timing="メイン",
    ))
    return card
