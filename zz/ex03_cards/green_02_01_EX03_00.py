from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex03_helpers import CARD_BATTLER_RACE, place_card_battler_base_minion_from_hand
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_02_01_EX03_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _place_battler(source: CardInstance, state: Any, _ctx: Context) -> None:
    place_card_battler_base_minion_from_hand(source, state, rested=True)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _place_battler,
            condition=_self_summoned,
            target_kind="hand_base_minion",
            min_targets=0,
            max_targets=1,
            optional=True,
            params={"race": CARD_BATTLER_RACE, "puts_targets_on_base": True},
            official_effect="自分の手札にある種族「カードバトラー」を持つベース・ミニオンカード1枚を、レスト状態でベースに置くことができる。その後、置かれたマナの【配置時】効果を発揮させる。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
