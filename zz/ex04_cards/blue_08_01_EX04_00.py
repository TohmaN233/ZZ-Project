from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex03_helpers import is_on_field, opponent_of
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_08_01_EX04_00"


def _self_on_field(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and is_on_field(source)


def _highest(minions: list[CardInstance]) -> list[CardInstance]:
    if not minions:
        return []
    ceiling = max(sum(card.card.cost.values()) for card in minions)
    return [card for card in minions if sum(card.card.cost.values()) == ceiling]


def _destroy_highest_then_ready(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    for target in _highest(list(opponent_of(state, source.owner).field)):
        if target.area is AreaType.FIELD and target in target.owner.field:
            engine.destroy_target(target, source)
    if is_on_field(source):
        engine.refresh_target(source)


def _paid_player_damage(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        _self_on_field(source, state, ctx)
        and state.active is source.owner
        and getattr(ctx, "damage_amount", 0) > 0
        and source.owner.movement_right_count >= 1
    )


def _dp2_kind(source: CardInstance, state: Any, _ctx: Context) -> str | None:
    engine = getattr(state, "engine", None)
    if engine is None or source.owner.movement_right_count < 1:
        return None
    if any(engine.effective_dp(minion) == 2 for minion in source.owner.field if is_on_field(minion)):
        return "ally_minion"
    return None


def _pay_and_ready_dp2(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source) or source.owner.movement_right_count < 1:
        return
    source.owner.movement_right_count -= 1
    targets = engine.select_target(
        source.owner,
        "ally_minion",
        1,
        1,
        filter_fn=lambda target: engine.effective_dp(target) == 2,
        source=source,
    )
    for target in targets:
        engine.refresh_target(target)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend([
        EffectSpec(
            EffectTiming.ON_MORPH,
            _destroy_highest_then_ready,
            condition=_self_on_field,
            active_areas=(AreaType.FIELD,),
            params={"all_targets": True, "highest_cost": True, "protection_operation": "destroy"},
            official_effect="相手の最もコストの高いミニオン全てを破壊する。その後、このミニオンをアクティブにする。",
            official_timing="変身時",
        ),
        EffectSpec(
            EffectTiming.ON_DAMAGE_PLAYER,
            _pay_and_ready_dp2,
            condition=_paid_player_damage,
            target_kind="ally_minion",
            target_kind_resolver=_dp2_kind,
            active_areas=(AreaType.FIELD,),
            params={"min_dp": 2, "max_dp": 2},
            official_effect="自分の移動権を1消費する。消費した場合、自分のDP2のミニオン1体をアクティブにする。",
            official_timing="自分のターン",
        ),
    ])
    return card
