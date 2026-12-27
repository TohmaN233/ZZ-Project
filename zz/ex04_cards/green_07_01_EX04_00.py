from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import is_on_field
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_07_01_EX04_00"
REST_TEXT = "相手のミニオン1体をレストする。"
TOGGLE_TEXT = "相手のミニオンを2体まで選択する。それらがアクティブ状態の場合、レストする。それらがレスト状態の場合、破壊する。"


def _self_on_field(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and is_on_field(source)


def _rest_one(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    for target in targets:
        engine.rest_target(target)


def _toggle_up_to_two(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    chosen = engine.select_target(source.owner, "enemy_minion", 0, 2, source=source)
    active = [target for target in chosen if not target.rested]
    rested = [target for target in chosen if target.rested]
    for target in active:
        engine.rest_target(target)
    for target in rested:
        if target.area is AreaType.FIELD and target in target.owner.field:
            engine.destroy_target(target, source)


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
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_MORPH,
            _toggle_up_to_two,
            condition=_self_on_field,
            target_kind="enemy_minion",
            min_targets=0,
            max_targets=2,
            active_areas=(AreaType.FIELD,),
            params={"protection_operation": "rest", "allow_variable_targets": True},
            official_effect=TOGGLE_TEXT,
            official_timing="変身時",
        )
    )
    for timing, label in ((EffectTiming.ON_SUMMON, "召喚時"), (EffectTiming.ON_ATTACK, "アタック時")):
        card.effects.append(
            EffectSpec(
                timing,
                _rest_one,
                condition=_self_on_field,
                target_kind="enemy_minion",
                active_areas=(AreaType.FIELD,),
                params={"self_event_only": True, "protection_operation": "rest"},
                official_effect=REST_TEXT,
                official_timing=label,
            )
        )
    return card
