from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "purple_07_01_EX04_00"
OFFICIAL = "相手のミニオン1体を、相手が選んで破壊する。"


def _self_attack(source, state, ctx) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and source in source.owner.field
        and state.active is source.owner
    )


def _self_destroyed(source, _state, ctx) -> bool:
    return isinstance(ctx.target, CardInstance) and ctx.target is source


def _opponent_chooses_destroy(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None:
        return
    opponent = state.players[1 - state.players.index(source.owner)]
    chosen = engine.select_target(opponent, "ally_minion", 0, 1, source=source)
    if chosen and chosen[0].area is AreaType.FIELD and chosen[0] in chosen[0].owner.field:
        engine.destroy_target(chosen[0], source)


def _enqueue_opponent_choice(source, state, ctx) -> None:
    """Attack declaration prompts the attacker, so hand the real choice to trigger defer."""
    engine = getattr(state, "engine", None)
    if engine is None or source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    step = EffectSpec(
        EffectTiming.ON_ATTACK,
        _opponent_chooses_destroy,
        target_kind="ally_minion",
        min_targets=1,
        max_targets=1,
        params={"target_chooser": "opponent", "protection_operation": "destroy"},
        official_effect=OFFICIAL,
        official_timing="アタック時",
    )
    engine.triggers.enqueue_source_effects(source, EffectTiming.ON_ATTACK, ctx, [step], after_pending=True)


def _spec(timing: EffectTiming, condition, label: str) -> EffectSpec:
    attack = timing is EffectTiming.ON_ATTACK
    return EffectSpec(
        timing,
        _enqueue_opponent_choice if attack else _opponent_chooses_destroy,
        condition=condition,
        target_kind=None if attack else "ally_minion",
        min_targets=0 if attack else 1,
        max_targets=1,
        params={
            "self_event_only": attack,
            "target_chooser": "opponent",
            "protection_operation": "destroy",
        },
        official_effect=OFFICIAL,
        official_timing=label,
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend(
        [
            _spec(EffectTiming.ON_ATTACK, _self_attack, "アタック時"),
            _spec(EffectTiming.ON_DESTROY, _self_destroyed, "破壊時"),
        ]
    )
    return card
