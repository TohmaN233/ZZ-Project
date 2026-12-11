from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_08_01_04_01"
ZODIAC_RACE = "光導"


def _red_free_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or target.area is not AreaType.HAND or source.owner is not target.owner:
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} cost reduction requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.RED})


def _own_zodiac_minion_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    attacker = ctx.source
    return (
        source.area is AreaType.FIELD
        and state.active is source.owner
        and isinstance(attacker, CardInstance)
        and attacker.owner is source.owner
        and attacker.area is AreaType.FIELD
        and attacker.card.type in (CardType.F_MINION, CardType.B_MINION)
        and ZODIAC_RACE in attacker.card.race_jp.split("|")
    )


def _this_minion_is_blocked(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.target is source
        and source.area is AreaType.FIELD
        and state.active is source.owner
        and isinstance(ctx.source, CardInstance)
        and ctx.source.owner is not source.owner
    )


def _damage_opponent(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} block effect requires an Engine")
    opponent = state.players[1 - state.players.index(source.owner)]
    engine._damage_player(opponent, 1, source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "BS|光導|ドラゴン"
    card.ability_jp = (
        "コスト軽減：赤\n"
        "【自分のターン】\n"
        "自分の種族「光導」を持つミニオンがアタックするたび、相手は必ずブロックする。\n"
        "【自分のターン】\n"
        "このミニオンがブロックされるたび、相手のプレイヤーに1ダメージを与える。"
    )
    card.cost_aura = _red_free_cost_reduction
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_ATTACK,
            fn=lambda _source, state, ctx: state.engine.apply_status_flag(ctx.source, "battle:must_be_blocked", "buff"),
            condition=_own_zodiac_minion_attacks,
            official_effect="自分の種族「光導」を持つミニオンがアタックするたび、相手は必ずブロックする。",
            official_timing="自分のターン",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_BLOCK,
            fn=_damage_opponent,
            condition=_this_minion_is_blocked,
            official_effect="このミニオンがブロックされるたび、相手のプレイヤーに1ダメージを与える。",
            official_timing="自分のターン",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
