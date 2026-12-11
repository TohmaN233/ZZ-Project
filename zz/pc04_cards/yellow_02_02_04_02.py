from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_02_02_04_02"
TYPHOON_ID = "yellow_07_02_04_00"


def _restrict_enemy_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        1,
        1,
        filter_fn=lambda target: sum(target.card.cost.values()) <= 6,
        source=source,
    )
    if not targets:
        return
    apply_restriction = getattr(engine, "apply_temporary_action_restriction", None)
    if apply_restriction is None:
        raise RuntimeError("Engine.apply_temporary_action_restriction is required for Airlock")
    target = targets[0]
    apply_restriction(
        target,
        blocked_actions=("attack", "block", "move"),
        expires_after_turn_owner=target.owner,
        expires_after_owner_turns=1,
    )


def _banish_and_add_typhoon(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, TYPHOON_ID)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_restrict_enemy_minion,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            params={"max_cost": 6},
            official_effect="相手のコスト6以下のミニオン1体は次の相手のターン終了時までアタック、ブロック、移動ができない。",
            official_timing="メイン",
            active_areas=(AreaType.RESOLVING,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_banish_and_add_typhoon,
            min_targets=0,
            max_targets=0,
            official_effect="このカードを除外して「ハライの第3魔法：タイフーン」1枚を手札に加える。",
            official_timing="メイン",
            active_areas=(AreaType.RESOLVING,),
        ),
    ))
    return card
