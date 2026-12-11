from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_02_01_04_01"
CORE_TARGET = "ally_colorless_nonminion_mana"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _convert_to_core(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, CORE_TARGET, 1, 1, source=source)
    if targets:
        engine.convert_mana_to_core(source.owner, targets[0], source=source)


def _self_retreated(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.BASE


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【召喚時】\n自分のミニオンカードでない無色マナ1つを「コア」に変更する。\n"
        "《ベース》\n【後退時】\n自分の種族「BS」を持つミニオン1体にBP+200を付与する。"
    )
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_SUMMON,
            fn=_convert_to_core,
            condition=_self_summoned,
            target_kind=CORE_TARGET,
            min_targets=1,
            max_targets=1,
            official_effect="自分のミニオンカードでない無色マナ1つを「コア」に変更する。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        ),
        build_effect(
            "stat_modifier",
            EffectTiming.MOVE_TO_BASE,
            condition=_self_retreated,
            target_kind="ally_minion",
            bp_delta=200,
            duration="permanent",
            races_any=("BS",),
            card_types=(CardType.F_MINION,),
            official_effect="自分の種族「BS」を持つミニオン1体にBP+200を付与する。",
            official_timing="後退時",
            active_areas=(AreaType.BASE,),
        ),
    ))
    return card
