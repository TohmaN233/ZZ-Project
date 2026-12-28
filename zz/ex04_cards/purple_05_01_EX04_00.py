from __future__ import annotations

from typing import Any

from zz.cards import CARD_REGISTRY
from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex04_helpers import ex04_print_id, ex04_token_effect
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_05_01_EX04_00"
TOKEN_ID = "purple_01_03_EX04_00"
OFFICIAL = "コスト3以下のミニオン1体を破壊できる。そうした場合、「マスカレイド・ドーパント」1体を出す。"


def _self_summoned(source, _state, ctx) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD and source in source.owner.field


def _self_destroyed(source, _state, ctx) -> bool:
    return isinstance(ctx.target, CardInstance) and ctx.target is source


def _left_field(minion) -> bool:
    return minion.area is not AreaType.FIELD or minion not in minion.owner.field


def _spawn_token(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    token = CARD_REGISTRY.get(ex04_print_id(source, TOKEN_ID))
    if engine is None or token is None:
        return
    engine.create_tokens(source.owner, [token], source=source)


def _optional_destroy_then_token(source, state, _ctx, timing: EffectTiming, label: str) -> None:
    engine = getattr(state, "engine", None)
    if engine is None:
        return
    chosen = engine.select_target(source.owner, "any_minion", 0, 1, source=source)
    if not chosen:
        return
    target = chosen[0]
    engine.destroy_target(target, source)
    if not _left_field(target):
        return
    step = EffectSpec(
        timing,
        _spawn_token,
        template_id="create_tokens",
        params={"amount": 1, "announcement_group": "ex04_nazca_token"},
        official_effect=ex04_token_effect(source, TOKEN_ID, OFFICIAL),
        official_timing=label,
        active_areas=(AreaType.FIELD, AreaType.TRASH),
    )
    engine.triggers.enqueue_source_effects(
        source,
        timing,
        Context(controller=source.owner, source=source),
        [step],
        after_pending=True,
    )


def _spec(timing: EffectTiming, condition, label: str) -> EffectSpec:
    def _fn(source, state, ctx, _timing=timing, _label=label):
        _optional_destroy_then_token(source, state, ctx, _timing, _label)

    return EffectSpec(
        timing,
        _fn,
        condition=condition,
        target_kind="any_minion",
        min_targets=0,
        max_targets=1,
        optional=True,
        params={
            "self_event_only": timing is EffectTiming.ON_SUMMON,
            "max_cost": 3,
            "protection_operation": "destroy",
            "announcement_group": "ex04_nazca_token",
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
            _spec(EffectTiming.ON_SUMMON, _self_summoned, "召喚時"),
            _spec(EffectTiming.ON_DESTROY, _self_destroyed, "破壊時"),
        ]
    )
    return card
