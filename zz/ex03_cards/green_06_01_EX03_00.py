from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_06_01_EX03_00"


def _own_flying_minion_summoned(source: CardInstance, state: Any, ctx: Context) -> bool:
    engine = state.engine
    summoned = ctx.source
    return (
        engine is not None
        and source.area is AreaType.FIELD
        and source in source.owner.field
        and isinstance(summoned, CardInstance)
        and summoned.owner is source.owner
        and summoned.area is AreaType.FIELD
        and summoned in summoned.owner.field
        and summoned.card.type in (CardType.F_MINION, CardType.B_MINION)
        and engine.has_keyword(summoned, Keyword.FLYING)
    )


def _refresh_self_on_flying_summon(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} refresh effect requires an Engine")
    if source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    engine.refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "飛来\n"
        "コスト軽減：緑\n"
        "【常時】\n"
        "自分の［飛来］を持つミニオンが召喚されるたび、このミニオンをアクティブにする。"
    )
    for keyword in (Keyword.FLYING, Keyword.COST_REDUCTION):
        if keyword not in card.keywords:
            card.keywords.append(keyword)
    card.cost_reduction_colors = frozenset({Color.GREEN})
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _refresh_self_on_flying_summon,
            condition=_own_flying_minion_summoned,
            official_effect="自分の［飛来］を持つミニオンが召喚されるたび、このミニオンをアクティブにする。",
            official_timing="常時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
