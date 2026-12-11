from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import (
    BS_RACE,
    CARD_BATTLER_RACE,
    CORE_ID,
    has_race,
    is_on_field,
    register_cost_reduction,
    require_engine,
)
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "red_06_01_EX03_00"
_DRAGON = "ドラゴン"


def _dragon_aura(source: CardInstance, target: CardInstance, state: Any) -> tuple[int, int]:
    if (
        not is_on_field(source)
        or state.active is not source.owner
        or target is source
        or target.owner is not source.owner
        or target.area is not AreaType.FIELD
        or not has_race(target.card, _DRAGON)
    ):
        return 0, 0
    return 100, 1


def _own_turn_end(source: CardInstance, state: Any, _ctx) -> bool:
    return is_on_field(source) and state.active is source.owner


def _activate_cores_and_matching_mana(source: CardInstance, state: Any, _ctx) -> None:
    engine = require_engine(state, CARD_ID)
    for mana in list(source.owner.base):
        if mana.area is not AreaType.BASE:
            continue
        if mana.card.id == CORE_ID or has_race(mana.card, BS_RACE) or has_race(mana.card, CARD_BATTLER_RACE):
            engine.refresh_target(mana)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_cost_reduction(card, {Color.RED})
    card.stat_aura = _dragon_aura
    card.effects.append(
        EffectSpec(
            EffectTiming.TURN_END,
            _activate_cores_and_matching_mana,
            condition=_own_turn_end,
            official_effect="自分のベースにある「コア」全てと、自分の種族「BS」または「カードバトラー」を持つマナ全てをアクティブにする。",
            official_timing="自分のターン終了時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
