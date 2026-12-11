from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_02_02_04_00"


def _grant_charge_and_resurge(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "ally_minion", 1, 1, source=source)
    if not targets:
        return
    target = targets[0]
    engine.add_keyword(target, Keyword.RUSH)
    engine.add_keyword(target, Keyword.REAWAKEN)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_grant_charge_and_resurge,
            target_kind="ally_minion",
            min_targets=1,
            max_targets=1,
            official_effect="自分のミニオン1体に［襲撃］と［再起］を付与する。",
            official_timing="メイン",
        )
    )
    return card
