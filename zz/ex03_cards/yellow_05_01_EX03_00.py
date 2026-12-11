from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.ex03_helpers import is_on_field, register_cost_reduction, require_engine, return_trash_magic_to_hand
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_05_01_EX03_00"
_COST = 2


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _is_cost_two_field_minion(card: CardInstance) -> bool:
    return card.card.type is CardType.F_MINION and sum(card.card.cost.values()) == _COST


def _summon_cost_two_and_shuffle(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    targets = engine.select_target(
        source.owner,
        "deck_card",
        1,
        1,
        filter_fn=_is_cost_two_field_minion,
        source=source,
    )
    if targets and targets[0] in source.owner.deck:
        engine.summon_from_deck(source.owner, targets[0])
    engine.rng.shuffle(source.owner.deck)


def _dealt_damage_on_own_turn(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and is_on_field(source)
        and state.active is source.owner
        and getattr(ctx, "damage_amount", 0) > 0
    )


def _return_yellow_magic(source: CardInstance, state: Any, _ctx: Context) -> None:
    if not is_on_field(source):
        return
    return_trash_magic_to_hand(source, state, color=Color.YELLOW)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.deck_buildable = False
    register_cost_reduction(card, {Color.YELLOW})
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _summon_cost_two_and_shuffle,
                condition=_self_summoned,
                target_kind="deck_card",
                min_targets=1,
                max_targets=1,
                params={
                    "card_type": CardType.F_MINION,
                    "min_cost": _COST,
                    "max_cost": _COST,
                    "puts_targets_on_field": True,
                },
                official_effect="自分はデッキの中からコスト2のフィールド・ミニオンカード1枚を出す。その後、自分のデッキをシャッフルする。",
                official_timing="召喚時",
                active_areas=(AreaType.FIELD,),
            ),
            *(
                EffectSpec(
                    timing,
                    _return_yellow_magic,
                    condition=_dealt_damage_on_own_turn,
                    target_kind="trash_magic",
                    min_targets=1,
                    max_targets=1,
                    params={"card_type": CardType.MAGIC, "color": Color.YELLOW},
                    official_effect="このミニオンがダメージを与えるたび、自分のトラッシュにある黄のマジックカード1枚を手札に戻す。",
                    official_timing="自分のターン",
                    active_areas=(AreaType.FIELD,),
                )
                for timing in (EffectTiming.ON_DAMAGE_PLAYER, EffectTiming.ON_DAMAGE_FORCE)
            ),
        )
    )
    return card
