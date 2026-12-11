from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_02_01_04_02"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _convert_colorless_mana_to_core(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} Core conversion requires an Engine")
    selected = engine.select_target(
        source.owner,
        "ally_colorless_nonminion_mana",
        1,
        1,
        source=source,
    )
    if selected:
        engine.convert_mana_to_core(source.owner, selected[0], source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = "【召喚時】自分のミニオンカードでない無色マナ1つを「コア」に変更する。"
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _convert_colorless_mana_to_core,
            condition=_self_summoned,
            target_kind="ally_colorless_nonminion_mana",
            min_targets=1,
            max_targets=1,
            official_effect="自分のミニオンカードでない無色マナ1つを「コア」に変更する。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
