from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_02_02_04_01"
OPEN_ID = "yellow_06_02_04_00"


def _grant_return_on_destroy(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "ally_minion", 1, 1, source=source)
    if not targets:
        return
    grant = getattr(engine, "grant_destroy_return_to_hand", None)
    if grant is None:
        raise RuntimeError("Engine.grant_destroy_return_to_hand is required for Release")
    grant(targets[0], source=source)


def _banish_and_add_open(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, OPEN_ID)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_grant_return_on_destroy,
            target_kind="ally_minion",
            min_targets=1,
            max_targets=1,
            official_effect="自分のミニオン1体に「【破壊時】このミニオンを手札に戻す。」を付与する。",
            official_timing="メイン",
            active_areas=(AreaType.RESOLVING,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_banish_and_add_open,
            min_targets=0,
            max_targets=0,
            official_effect="このカードを除外して「オリアナの第3魔法：オープン」1枚を手札に加える。",
            official_timing="メイン",
            active_areas=(AreaType.RESOLVING,),
        ),
    ))
    return card
