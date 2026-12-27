from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.ex03_helpers import is_on_field, opponent_of
from zz.ex04_cards._shard2_local import engine_of, morph_or_summon_trigger
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_08_01_EX04_00"
_COPY = "相手の【召喚時】または【変身時】を持つミニオン1体を除外する。この効果で除外したミニオンと同じミニオン1体を自分のフィールドに出す。"
_REFRESH = "ターンに1回、このミニオンをアクティブにする。"
_FLAG = "turn:ex04_ark_refresh"


def _destroyed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.target is source or getattr(ctx, "effect_carrier", None) is source


def _banish_and_copy(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not _destroyed(source, state, ctx):
        return
    opponent = opponent_of(state, source.owner)
    eligible = [
        ci for ci in opponent.field
        if is_on_field(ci)
        and morph_or_summon_trigger(ci)
        and engine._can_effect_select(source, ci, protection_operation="banish")
    ]
    if not eligible:
        return
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        1,
        1,
        filter_fn=lambda target: target in eligible and engine._can_effect_select(
            source, target, protection_operation="banish",
        ),
        source=source,
    )
    chosen = next((target for target in targets if target in eligible), None)
    if chosen is None or not is_on_field(chosen):
        return
    if not engine.banish_target(chosen, source=source, effect_controller=source.owner):
        return
    engine.create_minion_copy(source.owner, chosen, source=source)


def _can_refresh(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and is_on_field(source) and _FLAG not in source.flags


def _refresh(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not _can_refresh(source, state, ctx):
        return
    source.flags.add(_FLAG)
    engine.refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend([
        EffectSpec(
            EffectTiming.ON_DESTROY,
            _banish_and_copy,
            condition=_destroyed,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            params={
                "has_any_timing": (EffectTiming.ON_SUMMON, EffectTiming.ON_MORPH),
                "protection_operation": "banish",
                "creates_one_field_minion": True,
            },
            official_effect=_COPY,
            official_timing="破壊時",
            active_areas=(AreaType.FIELD, AreaType.TRASH),
        ),
        EffectSpec(
            EffectTiming.ON_ATTACK,
            _refresh,
            condition=_can_refresh,
            params={"once_per_turn_flag": _FLAG},
            official_effect=_REFRESH,
            official_timing="アタック時",
            active_areas=(AreaType.FIELD,),
        ),
    ])
    return card
