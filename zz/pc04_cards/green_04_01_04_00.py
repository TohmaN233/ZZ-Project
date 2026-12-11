from __future__ import annotations

from copy import copy
from typing import Any

from zz.cards import CARD_REGISTRY
from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_04_01_04_00"
FARTSOCK = "green_05_02_00_00"


def _is_green_evoker_mana(source: CardInstance, state: Any, _ctx: Context) -> bool:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    return sum(
        1
        for mana in source.owner.base
        if mana.card.type in (CardType.B_MINION, CardType.F_MINION)
        and "エヴォーカー" in mana.card.race_jp.split("|")
        and engine._mana_color_of(mana) is Color.GREEN
    ) >= 2


def _add_discounted_fartsock(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    fartsock = engine.add_card_from_outside_to_hand(source.owner, FARTSOCK)
    if fartsock.area is not AreaType.HAND:
        return
    marker = f"turn:bridget_free_cost2:{state.turn}"
    fartsock.flags.add(marker)
    fartsock.card = copy(fartsock.card)
    cast_turn = state.turn

    def _discount(target_source: CardInstance, target: CardInstance, current_state: Any) -> int:
        if (
            target_source is target
            and target.area is AreaType.HAND
            and target.card.id == FARTSOCK
            and marker in target.flags
            and current_state.turn == cast_turn
        ):
            return -2
        return 0

    fartsock.card.cost_aura = _discount


def _has_no_stacking_trigger(source: CardInstance, state: Any, ctx: Context) -> bool:
    entrant = ctx.source
    if (
        source.area is not AreaType.FIELD
        or state.active is not source.owner
        or not isinstance(entrant, CardInstance)
        or entrant is source
        or entrant.owner is not source.owner
        or entrant.area is not AreaType.FIELD
        or entrant.card.type is not CardType.F_MINION
        or entrant.card.printed_color not in (Color.GREEN, Color.COLORLESS)
        or sum(entrant.card.cost.values()) < 5
    ):
        return False
    sources = [
        card for card in source.owner.field
        if card.area is AreaType.FIELD and card.card.id == CARD_ID
    ]
    return bool(sources) and source.iid == min(card.iid for card in sources)


def _buff_and_draw(source: CardInstance, state: Any, ctx: Context) -> None:
    entrant = ctx.source
    engine = state.engine
    if engine is None or not isinstance(entrant, CardInstance):
        raise RuntimeError(f"{CARD_ID} requires an Engine and entering Minion")
    engine.modify_stat(entrant, bp_delta=200, duration="permanent")
    engine.draw(source.owner, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend((
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _add_discounted_fartsock,
            condition=lambda source, state, ctx: ctx.source is source and _is_green_evoker_mana(source, state, ctx),
            official_effect="自分のベースに緑の種族「エヴォーカー」を持つミニオンが2枚以上ある場合、「ファーツォーク」1枚を手札に加え、そのフリーコストをこのターン中2減らす。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            EffectTiming.ON_ENTER_FIELD,
            _buff_and_draw,
            condition=_has_no_stacking_trigger,
            official_effect="自分のターン中、他の緑または無色のコスト5以上のフィールド・ミニオンが出るたび、それはBP+200を得て、自分はカードを1枚引く。この効果は重複しない。",
            official_timing="常時",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
