from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_08_01_04_03"
ABILITY_JP = (
    "【召喚時】相手の破壊されたフォース1つ毎に、相手のミニオン1体を破壊する。"
)
ABILITY_EN = (
    "[When Summoned] For each of your opponent's destroyed Forces, destroy one opposing Minion."
)


def _destroyed_enemy_force_count(source: CardInstance, state: Any) -> int:
    opponent = state.players[1 - state.players.index(source.owner)]
    return state.engine.destroyed_forces_count(opponent)


def _self_summoned(source: CardInstance, state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD and _destroyed_enemy_force_count(source, state) > 0


def _destroy_for_each_force(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    count = _destroyed_enemy_force_count(source, state)
    if count <= 0:
        return
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        count,
        count,
        source=source,
    )
    for target in targets:
        engine.destroy_target(target, source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    card.ability_en = ABILITY_EN
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _destroy_for_each_force,
            condition=_self_summoned,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=9,
            params={"exact_target_count_from_opponent_destroyed_forces": True, "protection_operation": "destroy"},
            official_effect="相手の破壊されたフォース1つ毎に、相手のミニオン1体を破壊する。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
