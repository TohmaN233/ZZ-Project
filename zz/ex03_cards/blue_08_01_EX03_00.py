from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import has_any_blessing, opponent_of, register_cost_reduction, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_08_01_EX03_00"
_MIN_OWN_DP = 2
_MAX_ENEMY_DP = 1
_HAND_LOCK_COST = 5


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _destroy_low_dp_per_high_dp(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    count = sum(
        1
        for minion in source.owner.field
        if engine.effective_dp(minion) >= _MIN_OWN_DP
    )
    if count <= 0:
        return
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        count,
        count,
        filter_fn=lambda target: engine.effective_dp(target) <= _MAX_ENEMY_DP,
        source=source,
    )
    for target in targets:
        engine.destroy_target(target, source=source)


def _attacks_while_blessed(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and state.active is source.owner
        and has_any_blessing(source)
    )


def _lock_expensive_hand_cards(source: CardInstance, state: Any, _ctx: Context) -> None:
    if not has_any_blessing(source):
        return
    engine = require_engine(state, CARD_ID)
    engine.restrict_battle_hand_card_min_cost(opponent_of(state, source.owner), _HAND_LOCK_COST)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_cost_reduction(card, {Color.BLUE})
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _destroy_low_dp_per_high_dp,
                condition=_self_summoned,
                target_kind="enemy_minion",
                min_targets=1,
                max_targets=1,
                params={
                    "exact_target_count_from_own_min_dp": _MIN_OWN_DP,
                    "max_dp": _MAX_ENEMY_DP,
                    "protection_operation": "destroy",
                },
                official_effect="自分のDP2以上のミニオン1体毎に、相手のDP1以下のミニオン1体を破壊する。",
                official_timing="召喚時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _lock_expensive_hand_cards,
                condition=_attacks_while_blessed,
                official_effect="このミニオンに［加護］が付与されている場合、このバトル中、相手は手札にある本来のコストが5以上のカードを使用できない。",
                official_timing="アタック時",
                official_condition="このミニオンに［加護］が付与されている場合",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
