from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_04_02_04_00"


def _resolve_morale(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    for target in targets:
        engine.modify_stat(target, bp_delta=-300, duration="permanent")
    if state.active is not source.owner:
        for mana in list(source.owner.base):
            engine.refresh_target(mana)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_resolve_morale,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            params={"bp_delta": -300, "duration": "permanent"},
            official_effect="相手のミニオン1体にBP-300を付与する。相手のターンである場合、さらに、自分のマナ全てをアクティブにする。",
            official_timing="メイン/フラッシュ",
            active_areas=(AreaType.RESOLVING,),
        )
    )
    return card
