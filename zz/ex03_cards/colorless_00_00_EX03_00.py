from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.ex03_helpers import (
    BRAVE_RACE,
    ZODIAC_DEITY_RACE,
    has_race,
    is_self_placed_in_base,
    look_top_n_pick_to_hand,
    require_engine,
)
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_00_00_EX03_00"


def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return is_self_placed_in_base(source, ctx)


def _zodiac_or_brave_minion(card: CardInstance) -> bool:
    return card.card.type in (CardType.F_MINION, CardType.B_MINION) and (
        has_race(card, ZODIAC_DEITY_RACE) or has_race(card, BRAVE_RACE)
    )


def _look_top_seven(source: CardInstance, state: Any, _ctx: Context) -> None:
    if source.area is not AreaType.BASE or source not in source.owner.base:
        return
    look_top_n_pick_to_hand(
        source,
        state,
        top_n=7,
        target_kind="top7_card",
        filter_fn=_zodiac_or_brave_minion,
        optional=False,
    )


def _own_turn_end(source: CardInstance, state: Any, _ctx: Context) -> bool:
    return (
        source.area is AreaType.BASE
        and source in source.owner.base
        and state.active is source.owner
    )


def _refresh_self(source: CardInstance, state: Any, _ctx: Context) -> None:
    if source.area is not AreaType.BASE or source not in source.owner.base:
        return
    require_engine(state, CARD_ID).refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cannot_move = True
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_PLACE_BASE,
                _look_top_seven,
                condition=_self_placed,
                target_kind="top7_card",
                min_targets=1,
                max_targets=1,
                params={
                    "races_any": (ZODIAC_DEITY_RACE, BRAVE_RACE),
                    "card_types": (CardType.F_MINION, CardType.B_MINION),
                },
                official_effect=(
                    "自分のデッキを上から7枚を見て、その中の種族「光導」または「ブレイヴ」を持つミニオンカード1枚を公開して手札に加える。"
                    "残りをランダムにデッキの下に戻す。"
                ),
                official_timing="配置時",
                active_areas=(AreaType.BASE,),
            ),
            EffectSpec(
                EffectTiming.TURN_END,
                _refresh_self,
                condition=_own_turn_end,
                official_effect="このマナをアクティブにする。",
                official_timing="自分のターン終了時",
                active_areas=(AreaType.BASE,),
            ),
        )
    )
    return card
