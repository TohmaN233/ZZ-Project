from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_07_01_04_01"
BS_RACE = "BS"


def _green_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or source.card.id != CARD_ID or source.owner is not target.owner or target.area is not AreaType.HAND:
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.GREEN})


def _self_was_blocked_bs_minion(source: CardInstance, state: Any, ctx: Context) -> bool:
    attacker = ctx.target
    blocker = ctx.source
    return (
        source.area is AreaType.FIELD
        and state.active is source.owner
        and isinstance(attacker, CardInstance)
        and attacker.area is AreaType.FIELD
        and attacker.owner is source.owner
        and attacker.card.type in (CardType.F_MINION, CardType.B_MINION)
        and BS_RACE in attacker.card.race_jp.split("|")
        and isinstance(blocker, CardInstance)
        and blocker.owner is not source.owner
    )


def _rest_opposing_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if targets:
        engine.rest_target(targets[0])


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cost_aura = _green_cost_reduction
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_BLOCK,
        fn=_rest_opposing_minion,
        condition=_self_was_blocked_bs_minion,
        target_kind="enemy_minion",
        min_targets=1,
        max_targets=1,
        official_effect="自分の種族「BS」を持つミニオンがブロックされるたび、相手のミニオン1体をレストする。",
        official_timing="自分のターン",
        active_areas=(AreaType.FIELD,),
    ))
    return card
