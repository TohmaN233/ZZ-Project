from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex03_helpers import (
    CORE_ID,
    convert_colorless_mana_to_core,
    is_self_placed_in_base,
    require_engine,
)
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_00_00_EX03_03"


def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return is_self_placed_in_base(source, ctx)


def _on_place(source: CardInstance, state: Any, _ctx: Context) -> None:
    if source.area is not AreaType.BASE or source not in source.owner.base:
        return
    engine = require_engine(state, CARD_ID)
    convert_colorless_mana_to_core(source, state)
    engine.grant_next_opponent_turn_damage_place_core(
        source.owner,
        source=source,
        amount=1,
        rested=False,
    )


def _own_turn_end(source: CardInstance, state: Any, _ctx: Context) -> bool:
    return (
        source.area is AreaType.BASE
        and source in source.owner.base
        and state.active is source.owner
    )


def _activate_cores(source: CardInstance, state: Any, _ctx: Context) -> None:
    if source.area is not AreaType.BASE or source not in source.owner.base:
        return
    engine = require_engine(state, CARD_ID)
    for mana in list(source.owner.base):
        if mana.area is AreaType.BASE and mana.card.id == CORE_ID:
            engine.refresh_target(mana)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cannot_move = True
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_PLACE_BASE,
                _on_place,
                condition=_self_placed,
                target_kind="ally_colorless_nonminion_mana",
                min_targets=1,
                max_targets=1,
                official_effect=(
                    "自分のミニオンカードでない無色マナ1つを「コア」に変更する。"
                    "次の相手のターン中、自分のプレイヤーに「自分のプレイヤーかフォースにダメージを与えられるたび、「コア」1つをベースに置く。」を与える。"
                ),
                official_timing="配置時",
                active_areas=(AreaType.BASE,),
            ),
            EffectSpec(
                EffectTiming.TURN_END,
                _activate_cores,
                condition=_own_turn_end,
                official_effect="自分のベースにある「コア」全てをアクティブにする。",
                official_timing="自分のターン終了時",
                active_areas=(AreaType.BASE,),
            ),
        )
    )
    return card
