from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_03_01_04_01"
EVOKER_RACE = "エヴォーカー"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _return_low_cost_trash_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} retrieval effect requires an Engine")
    selected = engine.select_target(source.owner, "trash_field_minion", 1, 1, source=source)
    if selected:
        engine.add_to_hand(source.owner, selected[0], from_area=AreaType.TRASH)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【召喚時】自分のトラッシュにある、コストX以下のフィールド・ミニオンカード1枚を"
        "手札に戻す。Xは自分の種族「エヴォーカー」を持つ紫マナの数と同じとする。"
    )
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _return_low_cost_trash_minion,
            condition=_self_summoned,
            target_kind="trash_field_minion",
            min_targets=1,
            max_targets=1,
            params={"max_cost_from_owner_base_race_color": (EVOKER_RACE, Color.PURPLE)},
            official_effect=(
                "自分のトラッシュにある、コストX以下のフィールド・ミニオンカード1枚を手札に戻す。"
                "Xは自分の種族「エヴォーカー」を持つ紫マナの数と同じとする。"
            ),
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
