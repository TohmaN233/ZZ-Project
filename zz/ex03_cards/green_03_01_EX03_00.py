from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Keyword
from zz.ex03_helpers import BS_RACE, attach_core_to_unblessed_bs_minion
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_03_01_EX03_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _attach_core(source: CardInstance, state: Any, _ctx: Context) -> None:
    attach_core_to_unblessed_bs_minion(source, state)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    if Keyword.FLYING not in card.keywords:
        card.keywords.append(Keyword.FLYING)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _attach_core,
            condition=_self_summoned,
            target_kind="other_ally_minion",
            min_targets=1,
            max_targets=1,
            params={"race": BS_RACE, "requires_unblessed": True},
            official_effect="他の自分の[加護]が付与されていない、種族「BS」を持つミニオン1体に「コア」1つを付与する。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
