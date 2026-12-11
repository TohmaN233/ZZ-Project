from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_09_01_04_01"
BRAVE_RACE = "ブレイヴ"


def _white_free_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if (
        source is not target
        or source.area is not AreaType.HAND
        or source.owner is not target.owner
    ):
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} cost reduction requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.WHITE})


def _opponent_minion_attacked(source: CardInstance, _state: Any, ctx: Context) -> bool:
    attacker = ctx.source
    return (
        source.area is AreaType.FIELD
        and isinstance(attacker, CardInstance)
        and attacker.area is AreaType.FIELD
        and attacker.owner is not source.owner
        and attacker.card.type is CardType.F_MINION
    )


def _refresh_self(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} opponent-attack trigger requires an Engine")
    engine.refresh_target(source)


def _has_brave_blessing(target: CardInstance) -> bool:
    return any(
        mana.area is AreaType.BLESSING
        and BRAVE_RACE in mana.card.race_jp.split("|")
        for mana in target.blessings
    )


def _opponent_cannot_select_brave_blessed(
    target: CardInstance,
    effect_source: CardInstance | None,
    _state: Any,
) -> bool:
    return not (
        target.area is AreaType.FIELD
        and effect_source is not None
        and effect_source.owner is not target.owner
        and _has_brave_blessing(target)
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "コスト軽減：白\n"
        "【相手のターン】\n"
        "相手のミニオンがアタックするたび、このミニオンをアクティブにする。\n"
        "【加護時】\n"
        "種族「ブレイヴ」を持つ加護である場合、このミニオンに"
        "「【常時】このミニオンは相手の効果で選択できない。」を付与する。"
    )
    card.cost_aura = _white_free_cost_reduction
    card.effect_targetable = _opponent_cannot_select_brave_blessed
    card.effects.append(
        EffectSpec(
            timing=EffectTiming.ON_ATTACK,
            fn=_refresh_self,
            condition=_opponent_minion_attacked,
            official_effect="相手のミニオンがアタックするたび、このミニオンをアクティブにする。",
            official_timing="相手のターン",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
