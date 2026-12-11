from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color, Keyword
from zz.ex03_helpers import is_on_field
from zz.model import CardInstance, Context, Player
from zz.pc01 import _card_from_row


CARD_ID = "red_08_01_EX03_00"
_MAX_DESTROY_BP = 400


def _mana_color_count(owner: Player, state: Any, color: Color) -> int:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    return sum(
        1
        for mana in owner.base
        if mana.area is AreaType.BASE and engine._mana_color_of(mana) is color
    )


def _self_attacks_with_red_mana(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and source in source.owner.field
        and state.active is source.owner
        and _mana_color_count(source.owner, state, Color.RED) >= 1
    )


def _self_attacks_with_two_blue_mana(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and source in source.owner.field
        and state.active is source.owner
        and _mana_color_count(source.owner, state, Color.BLUE) >= 2
    )


def _destroy_low_bp_enemy_and_draw(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} attack effect requires an Engine")
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        1,
        1,
        filter_fn=lambda target: engine.effective_bp(target) <= _MAX_DESTROY_BP,
        source=source,
    )
    if not targets:
        return
    target = targets[0]
    destroyed_before = len(engine.destroy_events)
    engine.destroy_target(target, source=source)
    if any(event is target for event in engine.destroy_events[destroyed_before:]):
        engine.draw(source.owner, 1)


def _rest_force_to_refresh_self(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} attack effect requires an Engine")
    targets = engine.select_target(
        source.owner,
        "ally_force",
        0,
        1,
        filter_fn=lambda force: not force.destroyed and not force.rested,
        source=source,
    )
    if not targets:
        return
    force = targets[0]
    if force.destroyed or force.rested:
        return
    engine.rest_target(force)
    if force.rested and is_on_field(source):
        engine.refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    if Keyword.COST_REDUCTION not in card.keywords:
        card.keywords.append(Keyword.COST_REDUCTION)
    card.cost_reduction_colors = frozenset({Color.RED, Color.BLUE})
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _destroy_low_bp_enemy_and_draw,
                condition=_self_attacks_with_red_mana,
                target_kind="enemy_minion",
                min_targets=1,
                max_targets=1,
                params={"max_bp": _MAX_DESTROY_BP, "protection_operation": "destroy"},
                official_effect="相手のBP400以下のミニオン1体を破壊する。そうした場合、自分はカードを1枚引く。",
                official_timing="アタック時",
                official_condition="自分の赤マナがある場合",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _rest_force_to_refresh_self,
                condition=_self_attacks_with_two_blue_mana,
                target_kind="ally_force",
                min_targets=0,
                max_targets=1,
                optional=True,
                params={"only_active": True},
                official_effect="自分のフォース1つをレストできる。そうした場合、このミニオンをアクティブにする。",
                official_timing="アタック時",
                official_condition="自分の青マナが2つ以上ある場合",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
