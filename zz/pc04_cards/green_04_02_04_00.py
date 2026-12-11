from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_04_02_04_00"
ENTRY3_ID = "green_05_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _rest_targets_and_advance(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion", 2, 2, source=source)
    for target in targets:
        engine.rest_target(target)
        engine.prevent_activation_until_next_standby_end(target)
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, ENTRY3_ID)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_CAST_MAGIC,
        fn=_rest_targets_and_advance,
        condition=_self_cast,
        target_kind="enemy_minion",
        min_targets=2,
        max_targets=2,
        params={"card_types": (CardType.F_MINION, CardType.B_MINION), "max_cost_from_owner_life": True},
        official_effect=(
            "相手のコストX以下のミニオン2体をレストする。そのミニオンは次の相手のスタンバイフェイズ終了時までアクティブにならない。"
            "Xは自分のプレイヤーのライフと同じとする。その後、このカードを除外して「ウィップの第3魔法：フィニッシュブロウ」1枚を手札に加える。"
        ),
        official_timing="メイン",
    ))
    return card
