from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_02_02_04_00"


def _self_flash(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _marker(turn: int, owner_side: str) -> str:
    return f"pc04_shibari:{turn}:{owner_side}"


def _arm_destroy_on_player_damage(source: CardInstance, state: Any, _ctx: Context) -> None:
    source.flags.add(_marker(state.turn, source.owner.side.name))


def _damage_is_opposing_minion(source: CardInstance, state: Any, ctx: Context) -> bool:
    attacker = ctx.source
    target = ctx.target
    marker = _marker(state.turn, source.owner.side.name)
    return (
        marker in source.flags
        and target is source.owner
        and getattr(ctx, "damage_kind", None) == "minion_dp"
        and getattr(ctx, "damage_amount", 0) > 0
        and isinstance(attacker, CardInstance)
        and attacker.owner is not source.owner
        and attacker.area is AreaType.FIELD
        and attacker.card.type in (CardType.B_MINION, CardType.F_MINION)
    )


def _destroy_damaging_minion(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = state.engine
    attacker = ctx.source
    if engine is None or not isinstance(attacker, CardInstance):
        raise RuntimeError(f"{CARD_ID} damage response requires an Engine and Minion source")
    source.flags.discard(_marker(state.turn, source.owner.side.name))
    if attacker.area is AreaType.FIELD:
        engine.destroy_target(attacker, source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend((
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _arm_destroy_on_player_damage,
            condition=_self_flash,
            official_effect="このターン中、自分が相手のミニオンからライフダメージを受けたとき、そのミニオンを破壊する。",
            official_timing="フラッシュ",
        ),
        EffectSpec(
            EffectTiming.ON_DAMAGE_PLAYER,
            _destroy_damaging_minion,
            condition=_damage_is_opposing_minion,
            official_effect="このターン中、自分が相手のミニオンからライフダメージを受けたとき、そのミニオンを破壊する。",
            official_timing="フラッシュ",
            active_areas=(AreaType.TRASH, AreaType.REMOVED),
        ),
    ))
    return card
