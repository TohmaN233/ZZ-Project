from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_07_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _return_two_minions_and_banish(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        2,
        2,
        source=source,
    )
    for target in targets:
        engine.return_to_hand(target, source=source, effect_controller=source.owner)
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.effects.append(
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_return_two_minions_and_banish,
            condition=_self_cast,
            target_kind="enemy_minion",
            min_targets=2,
            max_targets=2,
            official_effect="相手のミニオン2体を手札に戻す。その後、このカードを除外する。",
            official_timing="メイン",
            active_areas=(AreaType.RESOLVING,),
        )
    )
    return card
