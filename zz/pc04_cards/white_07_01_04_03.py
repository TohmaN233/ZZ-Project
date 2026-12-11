from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_07_01_04_03"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _banish_up_to_two(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion", 2, 2, source=source)
    for target in targets:
        engine.banish_target(target, source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    if Keyword.REAWAKEN not in card.keywords:
        card.keywords.append(Keyword.REAWAKEN)
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_banish_up_to_two,
        condition=_self_summoned,
        target_kind="enemy_minion",
        min_targets=2,
        max_targets=2,
        params={"card_types": (CardType.F_MINION, CardType.B_MINION),
                "max_cost_from_owner_base_race_color": ("エヴォーカー", Color.WHITE),
                "protection_operation": "banish"},
        official_effect=(
            "相手のコストX以下のミニオン2体を除外する。"
            "Xは自分の種族「エヴォーカー」を持つ白マナの数と同じとする。"
        ),
        official_timing="召喚時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
