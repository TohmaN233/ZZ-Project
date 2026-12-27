from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.ex03_helpers import is_on_field
from zz.model import CardInstance, Context, ForceInstance
from zz.pc01 import _card_from_row


CARD_ID = "green_09_01_EX04_00"
TOGGLE_TEXT = "ミニオンまたはフォースを3つまで選択する。それらがアクティブ状態の場合、レストする。それらがレスト状態の場合、アクティブにする。"
AURA_TEXT = "相手のミニオンまたは相手のフォースがレストするたび、このミニオンにBP+100/DP+1を付与する。"
ATTACK_TEXT = "相手のミニオン1体か相手のフォース1つをレストする。それは次の自分のスタンバイフェイズ終了時までアクティブにならない。"


def _self_on_field(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and is_on_field(source)


def _toggle(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    chosen = engine.select_target(source.owner, "any_minion_or_force", 0, 3, source=source)
    active = [target for target in chosen if not getattr(target, "rested", False)]
    rested = [target for target in chosen if getattr(target, "rested", False)]
    for target in active:
        engine.rest_target(target)
    for target in rested:
        engine.refresh_target(target)


def _field_minion_or_force(item: Any) -> bool:
    if isinstance(item, ForceInstance):
        return True
    return (
        isinstance(item, CardInstance)
        and item.area is AreaType.FIELD
        and item in item.owner.field
        and item.card.type is CardType.F_MINION
    )


def _opponent_rested(source: CardInstance, state: Any, ctx: Context) -> bool:
    if not is_on_field(source):
        return False
    rested = ctx.target if isinstance(ctx.target, tuple) else (ctx.target,)
    return any(
        _field_minion_or_force(item) and getattr(item, "owner", None) is not source.owner
        for item in rested
        if item is not None
    )


def _grant_for_rests(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    rested = ctx.target if isinstance(ctx.target, tuple) else (ctx.target,)
    count = sum(
        1 for item in rested
        if item is not None and _field_minion_or_force(item) and getattr(item, "owner", None) is not source.owner
    )
    if count:
        engine.modify_stat(source, bp_delta=100 * count, dp_delta=count, duration="permanent")


def _rest_and_lock(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    targets = engine.select_target(source.owner, "enemy_minion_or_force", 1, 1, source=source)
    for target in targets:
        engine.rest_target(target)
        if isinstance(target, (CardInstance, ForceInstance)):
            engine.prevent_activation_until_next_standby_end(target, until_player=source.owner)


def _clause(timing: EffectTiming, label: str, *, self_only: bool) -> EffectSpec:
    params: dict[str, Any] = {"allow_variable_targets": True}
    if self_only:
        params["self_event_only"] = True
    return EffectSpec(
        timing,
        _toggle,
        condition=_self_on_field,
        target_kind="any_minion_or_force",
        min_targets=0,
        max_targets=3,
        active_areas=(AreaType.FIELD,),
        params=params,
        official_effect=TOGGLE_TEXT,
        official_timing=label,
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend([
        _clause(EffectTiming.ON_SUMMON, "召喚時", self_only=True),
        _clause(EffectTiming.ON_MORPH, "変身時", self_only=False),
        EffectSpec(
            EffectTiming.ON_REST,
            _grant_for_rests,
            condition=_opponent_rested,
            active_areas=(AreaType.FIELD,),
            official_effect=AURA_TEXT,
            official_timing="常時",
        ),
        EffectSpec(
            EffectTiming.ON_FORCE_RESTED,
            _grant_for_rests,
            condition=_opponent_rested,
            active_areas=(AreaType.FIELD,),
            official_effect=AURA_TEXT,
            official_timing="常時",
        ),
        EffectSpec(
            EffectTiming.ON_ATTACK,
            _rest_and_lock,
            condition=_self_on_field,
            target_kind="enemy_minion_or_force",
            active_areas=(AreaType.FIELD,),
            params={"self_event_only": True, "protection_operation": "rest"},
            official_effect=ATTACK_TEXT,
            official_timing="アタック時",
        ),
    ])
    return card
