from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming, build_effect
from zz.enums import AreaType, CardType, Keyword
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "white_00_00_04_06"


def _blesses_bs_cost_three_plus(_mana: CardInstance, target: CardInstance, _state: Any) -> bool:
    return (
        target.card.type in (CardType.F_MINION, CardType.B_MINION)
        and "BS" in target.card.race_jp.split("|")
        and sum(target.card.cost.values()) >= 3
    )


def _own_base_turn_end(source: CardInstance, state: Any, _ctx: Any) -> bool:
    return source.area is AreaType.BASE and state.active is source.owner


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = "加護：「BS」＋コスト3以上\n《ベース》\n【自分のターン終了時】\nこのマナをアクティブにする。"
    if Keyword.KAGO not in card.keywords:
        card.keywords.append(Keyword.KAGO)
    card.bless_condition = _blesses_bs_cost_three_plus
    card.boost_bp = int(str(row.get("boost_bp") or "0").strip())
    card.boost_dp = int(str(row.get("boost_dp") or "0").strip())
    card.effects.append(build_effect(
        "refresh_self",
        EffectTiming.TURN_END,
        condition=_own_base_turn_end,
        official_effect="このマナをアクティブにする。",
        official_timing="自分のターン終了時",
        active_areas=(AreaType.BASE,),
    ))
    return card
