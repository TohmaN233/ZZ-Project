from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_07_01_04_01"


def _yellow_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or target.area is not AreaType.HAND:
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} cost reduction requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.YELLOW})


def _qualifying_opponent_attack(source: CardInstance, state: Any, ctx: Context) -> bool:
    attacker = ctx.source
    return (
        source.area is AreaType.FIELD
        and source in source.owner.field
        and isinstance(attacker, CardInstance)
        and attacker.area is AreaType.FIELD
        and attacker in attacker.owner.field
        and attacker.owner is not source.owner
        and state.active is attacker.owner
        and state.active is not source.owner
        and attacker.card.type in (CardType.F_MINION, CardType.B_MINION)
        and sum(attacker.card.cost.values()) in {2, 3, 5, 7}
    )


def _heal_controller(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} attack effect requires an Engine")
    engine.heal(source.owner, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "コスト軽減：黄\n"
        "【相手のターン】\n"
        "相手のコスト2/3/5/7のミニオンがアタックするたび、自分のプレイヤーを1回復する。"
    )
    card.ability_en = (
        "Cost Reduction: Yellow\n"
        "[On Your Opponent's Turn]\n"
        "Whenever one of your opponent's minions with a cost of 2, 3, 5, or 7 attacks, "
        "restore 1 Life point."
    )
    card.cost_aura = _yellow_cost_reduction
    card.effects.append(
        EffectSpec(
            timing=EffectTiming.ON_ATTACK,
            fn=_heal_controller,
            condition=_qualifying_opponent_attack,
            official_effect="相手のコスト2/3/5/7のミニオンがアタックするたび、自分のプレイヤーを1回復する。",
            official_timing="相手のターン",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
