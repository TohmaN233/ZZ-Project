from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import is_on_field
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_03_01_EX04_01"
REST_TEXT = "相手のコスト3以下のミニオン1体をレストする。"


def _self_on_field(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and is_on_field(source)


def _rest_cost_3(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    for target in targets:
        engine.rest_target(target)


def _protect_from_opponent_destroy(protector: CardInstance, target: CardInstance, operation: str, state: Any) -> bool:
    return (
        protector is target
        and is_on_field(target)
        and state.active is target.owner
        and operation == "destroy"
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_damage_morph(
        card,
        colors=(Color.GREEN,),
        races=("仮面",),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」を持つ緑のミニオンに変身できる。",
    )
    rest_params = {"max_cost": 3, "protection_operation": "rest", "self_event_only": True}
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_ATTACK,
            _rest_cost_3,
            condition=_self_on_field,
            target_kind="enemy_minion",
            active_areas=(AreaType.FIELD,),
            params=rest_params,
            official_effect=REST_TEXT,
            official_timing="アタック時",
        )
    )
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_MORPH,
            _rest_cost_3,
            condition=_self_on_field,
            target_kind="enemy_minion",
            active_areas=(AreaType.FIELD,),
            params={"max_cost": 3, "protection_operation": "rest"},
            official_effect=REST_TEXT,
            official_timing="変身時",
        )
    )
    card.effect_protection = _protect_from_opponent_destroy
    return card
