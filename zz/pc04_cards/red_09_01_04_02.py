from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_09_01_04_02"
BRAVE_RACE = "ブレイヴ"


def _red_free_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or target.area is not AreaType.HAND or source.owner is not target.owner:
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} cost reduction requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.RED})


def _brave_blessings(source: CardInstance) -> int:
    return sum(
        mana.area is AreaType.BLESSING and BRAVE_RACE in mana.card.race_jp.split("|")
        for mana in source.blessings
    )


def _self_attacks_with_brave_blessing(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and state.active is source.owner
        and _brave_blessings(source) > 0
    )


def _self_attacks_with_two_brave_blessings(source: CardInstance, state: Any, ctx: Context) -> bool:
    return _self_attacks_with_brave_blessing(source, state, ctx) and _brave_blessings(source) > 1


def _destroy_one_small_enemy(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} attack effect requires an Engine")
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        1,
        1,
        filter_fn=lambda target: engine.effective_bp(target) <= 700,
        source=source,
    )
    for target in targets:
        engine.destroy_target(target, source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "BS|光導|ドラゴン"
    card.max_blessings = 2
    card.cost_aura = _red_free_cost_reduction
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_ATTACK,
            fn=_destroy_one_small_enemy,
            condition=_self_attacks_with_brave_blessing,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            params={"max_bp": 700, "protection_operation": "destroy", "announcement_group": "brave_attack"},
            official_effect="このミニオンに付与されている種族「ブレイヴ」を持つ［加護］1つ毎に、相手のBP700以下のミニオン1体を破壊する。",
            official_timing="アタック時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_ATTACK,
            fn=_destroy_one_small_enemy,
            condition=_self_attacks_with_two_brave_blessings,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            params={"max_bp": 700, "protection_operation": "destroy", "announcement_group": "brave_attack"},
            official_effect="このミニオンに付与されている種族「ブレイヴ」を持つ［加護］1つ毎に、相手のBP700以下のミニオン1体を破壊する。",
            official_timing="アタック時",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
