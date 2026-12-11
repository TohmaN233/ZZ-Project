from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, effect_target_filter
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_02_02_02r_00"


def _destroyed_source_has_eligible_target(source: CardInstance, state: Any, ctx: Context) -> bool:
    if ctx.target is not source or source.area is not AreaType.TRASH:
        return False
    effect = next(
        effect
        for effect in source.card.effects
        if effect.timing is EffectTiming.ON_DESTROY
        and effect.fn is _destroy_opponent_minion_at_force_threshold
    )
    engine = state.engine
    return bool(engine._eligible_targets(source.owner, "enemy_minion",
                                        filter_fn=effect_target_filter(engine, effect, source=source), source=source))


def _destroy_opponent_minion_at_force_threshold(
    source: CardInstance,
    state: Any,
    _ctx: Context,
) -> None:
    engine = state.engine
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if targets:
        engine.destroy_target(targets[0], source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects = list(card.effects) + [
        EffectSpec(
            timing=EffectTiming.ON_DESTROY,
            fn=_destroy_opponent_minion_at_force_threshold,
            condition=_destroyed_source_has_eligible_target,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            params={"card_types": (CardType.F_MINION, CardType.B_MINION),
                    "max_dp_from_opponent_destroyed_forces": True, "protection_operation": "destroy"},
            active_areas=(AreaType.TRASH,),
            official_effect="相手の破壊されたフォース数以下のDPを持つ相手ミニオン1体を破壊する",
            official_timing="破壊時",
        )
    ]
    return card
