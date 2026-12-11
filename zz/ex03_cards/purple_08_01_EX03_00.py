from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.ex03_helpers import has_core_blessing, has_race, is_on_field, register_cost_reduction, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_08_01_EX03_00"
_ATTACK_RACES = ("デーモン", "モンスター")


def _core_tax(source: CardInstance, target: CardInstance, _state: Any) -> int:
    if not is_on_field(source) or not has_core_blessing(source):
        return 0
    if (
        target.owner is source.owner
        or target.area is not AreaType.HAND
        or target.card.type is not CardType.F_MINION
    ):
        return 0
    return 1


def _demon_or_monster_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    attacker = ctx.source
    return (
        is_on_field(source)
        and state.active is source.owner
        and isinstance(attacker, CardInstance)
        and attacker.owner is source.owner
        and attacker.area is AreaType.FIELD
        and any(has_race(attacker.card, race) for race in _ATTACK_RACES)
    )


def _grant_bp_minus_300(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if not targets:
        return
    engine.modify_stat(targets[0], bp_delta=-300, duration="permanent")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_cost_reduction(card, {Color.PURPLE})
    card.cost_aura = _core_tax
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_ATTACK,
            _grant_bp_minus_300,
            condition=_demon_or_monster_attacks,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            official_effect="自分の種族「デーモン」または「モンスター」を持つミニオンがアタックするたび、相手のミニオン1体にBP-300を付与する。",
            official_timing="自分のターン",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
