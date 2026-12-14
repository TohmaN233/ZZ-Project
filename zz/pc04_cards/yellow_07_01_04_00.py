from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_07_01_04_00"
REFRESH_FLAG = "turn:pc04_hawk_swordsman_refresh"


def _yellow_evoker_mana_count(owner: Any, engine: Any) -> int:
    return sum(
        1
        for mana in owner.base
        if mana.card.type is CardType.B_MINION
        and "エヴォーカー" in mana.card.race_jp.split("|")
        and engine._mana_color_of(mana) is Color.YELLOW
    )


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _refresh_on_attack(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and state.active is source.owner
        and _yellow_evoker_mana_count(source.owner, state.engine) >= 2
        and REFRESH_FLAG not in source.flags
    )


def _refresh_self_once(source: CardInstance, state: Any, _ctx: Context) -> None:
    source.flags.add(REFRESH_FLAG)
    state.engine.refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend((
        build_effect(
            "return_to_hand",
            EffectTiming.ON_SUMMON,
            condition=_self_summoned,
            target_kind="enemy_minion",
            max_cost=7,
            official_effect="相手のコスト7以下のミニオン1体を手札に戻す。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_ATTACK,
            fn=_refresh_self_once,
            condition=_refresh_on_attack,
            params={"once_per_turn_flag": REFRESH_FLAG},
            official_effect="自分の種族「エヴォーカー」を持つ黄マナが2つ以上ある場合、ターンに1回、このミニオンをアクティブにする。",
            official_timing="アタック時",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
