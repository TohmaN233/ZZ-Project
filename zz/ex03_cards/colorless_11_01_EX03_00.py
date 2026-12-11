from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import distinct_colored_mana_count, opponent_magic_untargetable, register_cost_reduction
from zz.pc01 import _card_from_row


CARD_ID = "colorless_11_01_EX03_00"


def _three_colored_mana(source, state, _ctx) -> bool:
    return distinct_colored_mana_count(source.owner, state) >= 3


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_cost_reduction(card, {Color.RED, Color.WHITE, Color.PURPLE})
    card.effect_targetable = opponent_magic_untargetable
    card.effects.append(
        EffectSpec(
            EffectTiming.CONTINUOUS,
            lambda _source, _state, _ctx: None,
            condition=_three_colored_mana,
            params={"lock_opponent_minion_refresh": True},
            official_effect="自分のベースに有色マナが3色以上ある場合、相手のミニオン全てはアクティブにならない。",
            official_timing="常時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
