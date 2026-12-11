from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_09_01_04_00"
_BLESSED_PASSIVE = "pc04:red_09_01_04_00:blessed_passive"


def _red_free_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or target.area is not AreaType.HAND or source.owner is not target.owner:
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} cost reduction requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.RED})


def _own_minion_attacks_on_own_turn(source: CardInstance, state: Any, ctx: Context) -> bool:
    attacker = ctx.source
    return (
        source.area is AreaType.FIELD
        and state.active is source.owner
        and isinstance(attacker, CardInstance)
        and attacker.owner is source.owner
        and attacker.area is AreaType.FIELD
        and attacker.card.type in (CardType.F_MINION, CardType.B_MINION)
    )


def _force_selected_minion_to_block(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = state.engine
    attacker = ctx.source
    if engine is None or not isinstance(attacker, CardInstance):
        raise RuntimeError(f"{CARD_ID} forced-block effect requires an Engine and attacking Minion")
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        0,
        1,
        source=source,
    )
    if not targets:
        return
    blocker = targets[0]
    engine.refresh_target(blocker)
    # The shared battle resolver consumes this battle-scoped marker and clears it
    # with the rest of the battle state after combat.
    attacker.flags.add(f"battle:force_block_iid:{blocker.iid}")


def _self_is_blessed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _mark_blessed_passive(source: CardInstance, _state: Any, _ctx: Context) -> None:
    source.flags.add(_BLESSED_PASSIVE)


def _self_wins_minion_battle_after_blessing(source: CardInstance, _state: Any, ctx: Context) -> bool:
    loser = ctx.target
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and _BLESSED_PASSIVE in source.flags
        and isinstance(loser, CardInstance)
        and loser.owner is not source.owner
        and loser.card.type in (CardType.F_MINION, CardType.B_MINION)
    )


def _destroy_small_opponent_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} battle-win effect requires an Engine")
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        1,
        1,
        filter_fn=lambda target: engine.effective_bp(target) <= 800,
        source=source,
    )
    for target in targets:
        engine.destroy_target(target, source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cost_aura = _red_free_cost_reduction
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_ATTACK,
            fn=_force_selected_minion_to_block,
            condition=_own_minion_attacks_on_own_turn,
            target_kind="enemy_minion",
            min_targets=0,
            max_targets=1,
            optional=True,
            official_effect=(
                "自分のミニオンがアタックするたび、相手のミニオン1体を選択できる。そうした場合、そのミニオンをアクティブにして、このバトル中に必ずブロックさせる。"
            ),
            official_timing="自分のターン",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_BLESS,
            fn=_mark_blessed_passive,
            condition=_self_is_blessed,
            official_effect=(
                "このミニオンに「【常時】このミニオンがバトルに勝利するたび、相手のBP800以下のミニオン1体を破壊する。」を付与する。"
            ),
            official_timing="加護時",
            active_areas=(AreaType.FIELD,),
        ),
        build_effect(
            "destroy_targets",
            EffectTiming.ON_BATTLE_WIN,
            condition=_self_wins_minion_battle_after_blessing,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            max_bp=800,
            exclude_battle_loser=True,
            protection_operation="destroy",
            official_effect="このミニオンがバトルに勝利するたび、相手のBP800以下のミニオン1体を破壊する。",
            official_timing="常時",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
