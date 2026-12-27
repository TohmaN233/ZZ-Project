from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import is_on_field, opponent_of
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_07_01_EX04_00"


def _self_on_field(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and is_on_field(source)


def _lowest(engine: Any, minions: list[CardInstance]) -> list[CardInstance]:
    if not minions:
        return []
    floor = min(sum(card.card.cost.values()) for card in minions)
    return [card for card in minions if sum(card.card.cost.values()) == floor]


def _move_lowest(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    targets = _lowest(engine, list(opponent_of(state, source.owner).field))
    movable = [target for target in targets if engine.can_move_field_minion_to_base(target)]
    if movable:
        engine.move_targets_to_base_asking_owners(movable, rested=True, source=source)


def _destroy_lowest_then_ready(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    targets = _lowest(engine, list(opponent_of(state, source.owner).field))
    for target in targets:
        if target.area is AreaType.FIELD and target in target.owner.field:
            engine.destroy_target(target, source)
    if is_on_field(source):
        engine.refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_damage_morph(
        card,
        colors=(Color.BLUE,),
        races=("仮面",),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」を持つ青のミニオンに変身できる。",
    )
    card.effects.extend([
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _move_lowest,
            condition=_self_on_field,
            template_id="move_to_base_targets",
            target_kind="enemy_minion",
            active_areas=(AreaType.FIELD,),
            params={"self_event_only": True, "moves_targets_to_base": True, "all_targets": True, "lowest_cost": True},
            official_effect="相手の最もコストの低いミニオン全てをレスト状態でベースに移動させる。",
            official_timing="召喚時",
        ),
        EffectSpec(
            EffectTiming.ON_MORPH,
            _destroy_lowest_then_ready,
            condition=_self_on_field,
            active_areas=(AreaType.FIELD,),
            params={"all_targets": True, "lowest_cost": True, "protection_operation": "destroy"},
            official_effect="相手の最もコストの低いミニオン全てを破壊する。その後、このミニオンをアクティブにする。",
            official_timing="変身時",
        ),
    ])
    return card
