from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming, build_effect
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_06_01_04_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        build_effect(
            "move_to_base_targets",
            EffectTiming.ON_SUMMON,
            condition=_self_summoned,
            target_kind="enemy_minion",
            all_targets=True,
            card_types=(CardType.F_MINION, CardType.B_MINION),
            max_cost_from_owner_base_race_color=("エヴォーカー", Color.BLUE),
            official_effect="X以下の相手のミニオンをすべてレスト状態でベースに移動させる。Xは自分のベースにある青のエヴォーカー・マナの数。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
