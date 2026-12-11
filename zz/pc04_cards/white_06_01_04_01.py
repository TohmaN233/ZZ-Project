from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_06_01_04_01"
CORE_ID = "colorless_00_00_04_03"


def _has_core(source: CardInstance) -> bool:
    return any(mana.area is AreaType.BLESSING and mana.card.id == CORE_ID for mana in source.blessings)


def _core_protects_bs_minions(protector: CardInstance, target: CardInstance, operation: str, state: Any) -> bool:
    return (
        protector.area is AreaType.FIELD
        and _has_core(protector)
        and state.active is not protector.owner
        and target.owner is protector.owner
        and target.area is AreaType.FIELD
        and target.card.type in (CardType.F_MINION, CardType.B_MINION)
        and "BS" in target.card.race_jp.split("|")
        and operation == "destroy"
    )


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _return_small_opponents(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    opponent = state.players[1 - state.players.index(source.owner)]
    for target in list(opponent.field):
        if (
            target.area is AreaType.FIELD
            and target.card.type in (CardType.F_MINION, CardType.B_MINION)
            and engine.effective_bp(target) <= 300
        ):
            engine.return_to_hand(target, source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effect_protection = _core_protects_bs_minions
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_return_small_opponents,
        condition=_self_summoned,
        official_effect="相手のBP300以下のミニオン全てを手札に戻す。",
        official_timing="召喚時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
