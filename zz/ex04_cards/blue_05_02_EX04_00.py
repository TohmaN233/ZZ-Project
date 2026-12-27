from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.ex04_helpers import register_trash_return_on_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_05_02_EX04_00"
OFFICIAL = "ターンプレイヤーの移動権全てを消費する。このターン中、相手のミニオン1体を、消費した移動権1毎に、BP-400して、本来の数値をDP-1する。"
TRASH = "自分のミニオンが変身するたび、このカードを手札に戻す。この効果は重複しない。"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _debuff_kind(source: CardInstance, state: Any, _ctx: Context) -> str | None:
    if state.active.movement_right_count > 0:
        return "enemy_minion"
    return None


def _consume_and_debuff(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None:
        return
    turn_player = state.active
    spent = turn_player.movement_right_count
    turn_player.movement_right_count = 0
    if spent <= 0:
        return
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    for target in targets:
        original_dp = target.card.dp
        dp_loss = min(spent, original_dp)
        engine.modify_stat(
            target,
            bp_delta=-400 * spent,
            dp_delta=-dp_loss,
            duration="turn",
        )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    for timing in (EffectTiming.ON_CAST_MAGIC, EffectTiming.FLASH_ACTIVATED):
        card.effects.append(
            EffectSpec(
                timing,
                _consume_and_debuff,
                condition=_self_cast,
                target_kind="enemy_minion",
                target_kind_resolver=_debuff_kind,
                params={"protection_operation": "debuff"},
                official_effect=OFFICIAL,
                official_timing="メイン／フラッシュ",
            )
        )
    register_trash_return_on_morph(card, official_effect=TRASH)
    return card
