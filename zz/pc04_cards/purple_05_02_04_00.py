from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_05_02_04_00"
ABILITY_JP = (
    "このカードは種族「アルカナ」を持つ。\n"
    "【メイン】\n"
    "相手のミニオン1体を破壊する。この効果で破壊したミニオンのDP分、"
    "相手のデッキを上から破棄する。その後、このカードを除外する。"
)


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _destroy_and_mill_by_dp(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if not targets:
        return
    target = targets[0]
    discarded_count = engine.effective_dp(target)
    engine.destroy_target(target, source=source)
    if target.area is AreaType.FIELD:
        return

    opponent = state.players[1 - state.players.index(source.owner)]
    engine.mill_deck(opponent, discarded_count, source=source)
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _destroy_and_mill_by_dp,
            condition=_self_cast,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            params={"protection_operation": "destroy"},
            official_effect=ABILITY_JP,
            official_timing="メイン",
        )
    )
    return card
