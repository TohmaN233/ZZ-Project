from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_06_01_04_01"


def _red_free_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or target.area is not AreaType.HAND or source.owner is not target.owner:
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} cost reduction requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.RED})


def _self_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and state.active is source.owner
    )


def _force_active_opponent_to_block(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} attack effect requires an Engine")
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        1,
        1,
        filter_fn=lambda target: not target.rested,
        source=source,
    )
    if targets:
        source.flags.add(f"battle:force_block_iid:{targets[0].iid}")


def _self_blessed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "コスト軽減：赤\n"
        "【アタック時】\n"
        "相手のアクティブ状態であるミニオン1体を選択する。このバトル中、そのミニオンは必ずブロックする。\n"
        "【加護時】\n相手のBP600以下のミニオン1体を破壊する。"
    )
    card.cost_aura = _red_free_cost_reduction
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_ATTACK,
            fn=_force_active_opponent_to_block,
            condition=_self_attacks,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            params={"only_active": True, "battle_scoped_forced_blocker": True},
            official_effect=(
                "相手のアクティブ状態であるミニオン1体を選択する。このバトル中、そのミニオンは必ずブロックする。"
            ),
            official_timing="アタック時",
            active_areas=(AreaType.FIELD,),
        ),
        build_effect(
            "destroy_targets",
            EffectTiming.ON_BLESS,
            condition=_self_blessed,
            target_kind="enemy_minion",
            max_targets=1,
            max_bp=600,
            protection_operation="destroy",
            official_effect="相手のBP600以下のミニオン1体を破壊する。",
            official_timing="加護時",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
