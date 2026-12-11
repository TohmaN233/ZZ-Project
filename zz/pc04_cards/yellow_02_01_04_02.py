from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_02_01_04_02"


def _self_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and state.active is source.owner
    )


def _lock_target_until_owner_turn_end(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} attack effect requires an Engine")
    source_bp = engine.effective_bp(source)
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        1,
        1,
        source=source,
        filter_fn=lambda target: engine.effective_bp(target) <= source_bp,
    )
    if targets:
        engine.apply_status_flag(targets[0], "pc01r:locked_until_owner_turn_end", "debuff")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_en = (
        "[When Attacking]\n"
        "Select one of your opponent's Minions with BP equal to or lower than this Minion. "
        "Until the end of their next turn, it cannot attack, block or move."
    )
    card.effects.append(
        EffectSpec(
            timing=EffectTiming.ON_ATTACK,
            fn=_lock_target_until_owner_turn_end,
            condition=_self_attacks,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            params={"max_bp_from_source": True},
            official_effect=(
                "このミニオンのBP以下の相手のミニオン1体を選択する。"
                "次の相手のターン終了時まで、そのミニオンはアタックもブロックも移動もできない。"
            ),
            official_timing="アタック時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
