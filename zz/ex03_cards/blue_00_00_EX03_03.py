from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex03_helpers import (
    GIANT_RACE,
    GOLEM_RACE,
    convert_colorless_mana_to_core,
    is_self_placed_in_base,
    require_engine,
)
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_00_00_EX03_03"


def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return is_self_placed_in_base(source, ctx)


def _on_place(source: CardInstance, state: Any, _ctx: Context) -> None:
    if source.area is not AreaType.BASE or source not in source.owner.base:
        return
    engine = require_engine(state, CARD_ID)
    convert_colorless_mana_to_core(source, state)
    engine.grant_turn_refresh_minion_buff(
        source.owner,
        races_any=(GOLEM_RACE, GIANT_RACE),
        bp_delta=100,
        dp_delta=1,
        source=source,
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cannot_move = True
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_PLACE_BASE,
            _on_place,
            condition=_self_placed,
            target_kind="ally_colorless_nonminion_mana",
            min_targets=1,
            max_targets=1,
            official_effect=(
                "自分のミニオンカードでない無色マナ1つを「コア」に変更する。"
                "このターン中、自分のプレイヤーに「自分の種族「ゴレイム」または「ジャイアント」を持つミニオンがアクティブになるたび、"
                "そのミニオンにBP+100/DP+1を付与する。」を与える。"
            ),
            official_timing="配置時",
            active_areas=(AreaType.BASE,),
        )
    )
    return card
