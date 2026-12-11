from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_07_01_04_00"


def _gray_fox_cost_aura(source: CardInstance, target: CardInstance, state: Any) -> int:
    if (
        source is not target
        or source.card.id != CARD_ID
        or source.owner is not target.owner
        or target.area is not AreaType.HAND
        or state.active is not source.owner
    ):
        return 0
    has_elf = any(
        minion.area is AreaType.FIELD
        and minion.card.type in (CardType.F_MINION, CardType.B_MINION)
        and "エルフ" in minion.card.race_jp.split("|")
        for minion in source.owner.field
    )
    return -3 if has_elf else 0


def _self_attack(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _debuff_rested_opponents(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    opponent = state.players[1 - state.players.index(source.owner)]
    for target in list(opponent.field):
        if (
            target.area is AreaType.FIELD
            and target.card.type in (CardType.F_MINION, CardType.B_MINION)
            and target.rested
        ):
            engine.modify_stat(target, bp_delta=-300, duration="permanent")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【自分のターン】\\n自分の種族「エルフ」を持つミニオンがいる場合、自分の手札にあるこのカードのフリーコストは3減らされる。\\n"
        "【アタック時】\\n相手のレスト状態であるミニオン全てにBP-300を付与する。"
    )
    card.ability_en = (
        "[On Your Turn] If you have a Minion belonging to the Elf class on your Field, reduce this card's Free Cost in your hand by 3.\\n"
        "[When Attacking] Give all of your opponent's Minions in the Rest State -300BP."
    )
    card.cost_aura = _gray_fox_cost_aura
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_ATTACK,
        fn=_debuff_rested_opponents,
        condition=_self_attack,
        official_effect="相手のレスト状態であるミニオン全てにBP-300を付与する。",
        official_timing="アタック時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
