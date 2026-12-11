from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import is_on_field, register_cost_reduction, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_07_01_EX03_00"
_REST_COUNT = 2


def _self_blocked(source: CardInstance, state: Any, ctx: Context) -> bool:
    return is_on_field(source) and state.active is source.owner and ctx.source is source


def _rest_two_enemies(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        _REST_COUNT,
        _REST_COUNT,
        source=source,
    )
    for target in targets:
        engine.rest_target(target)


def _dealt_own_dp(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and state.active is source.owner
        and getattr(ctx, "damage_kind", None) == "minion_dp"
        and getattr(ctx, "damage_amount", 0) > 0
    )


def _bounce_one_enemy(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if not targets:
        return
    engine.return_to_hand(targets[0], source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.deck_buildable = False
    register_cost_reduction(card, {Color.GREEN})
    bounce = dict(
        condition=_dealt_own_dp,
        target_kind="enemy_minion",
        min_targets=1,
        max_targets=1,
        params={"protection_operation": "return_to_hand"},
        official_effect="このミニオンがDPによるダメージを与えるたび、相手のミニオン1体を手札に戻す。",
        official_timing="自分のターン",
        active_areas=(AreaType.FIELD,),
    )
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_BLOCKED,
                _rest_two_enemies,
                condition=_self_blocked,
                target_kind="enemy_minion",
                min_targets=_REST_COUNT,
                max_targets=_REST_COUNT,
                params={"protection_operation": "rest"},
                official_effect="このミニオンがブロックされるたび、相手のミニオン2体をレストする。",
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
            *(
                EffectSpec(timing, _bounce_one_enemy, **bounce)
                for timing in (EffectTiming.ON_DAMAGE_PLAYER, EffectTiming.ON_DAMAGE_FORCE)
            ),
        )
    )
    return card
