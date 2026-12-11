from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_05_01_04_01"
BLUE_REDUCERS = frozenset({CARD_ID, "blue_08_01_04_01"})


def blue_reducer_cost_aura(source: CardInstance, target: CardInstance, state: Any) -> int:
    if (
        source is not target
        or source.card.id not in BLUE_REDUCERS
        or target.area is not AreaType.HAND
        or source.owner is not target.owner
    ):
        return 0
    engine = state.engine
    if engine is None:
        return 0
    return -engine.pc04_cost_reduction(source.owner, {Color.BLUE})


def _own_attack_player(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and state.active is source.owner
        and ctx.target in state.players
        and ctx.target is not source.owner
    )


def _bonus_dp_for_blessed_colored_mana(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    count = sum(
        mana.area is AreaType.BASE
        and engine._mana_color_of(mana) is not Color.COLORLESS
        and (engine.has_keyword(mana, Keyword.BLESS) or engine.has_keyword(mana, Keyword.KAGO))
        for mana in source.owner.base
    )
    if count:
        engine.modify_stat(source, dp_delta=count, duration="battle")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cost_aura = blue_reducer_cost_aura
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_ATTACK,
            _bonus_dp_for_blessed_colored_mana,
            condition=_own_attack_player,
            official_effect="自分のベースにある加護を持つ有色マナ1つにつき、このバトルの間DP+1する。",
            official_timing="アタック時",
        )
    )
    return card
