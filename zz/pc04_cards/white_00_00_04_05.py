from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType, CardType, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_00_00_04_05"
CORE_TARGET = "ally_colorless_nonminion_mana"


def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.BASE


def _convert_to_core(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, CORE_TARGET, 1, 1, source=source)
    if targets:
        engine.convert_mana_to_core(source.owner, targets[0], source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "《ベース》\n【配置時】\n"
        "自分のミニオンカードでない無色マナ1つを「コア」に変更する。その後、"
        "自分の種族「BS」を持つミニオン1体に［再起］を付与する。\n"
        "《ベース》\nこのマナは移動できない。"
    )
    card.cannot_move = True
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_PLACE_BASE,
            fn=_convert_to_core,
            condition=_self_placed,
            target_kind=CORE_TARGET,
            min_targets=1,
            max_targets=1,
            official_effect="自分のミニオンカードでない無色マナ1つを「コア」に変更する。",
            official_timing="配置時",
            active_areas=(AreaType.BASE,),
        ),
        build_effect(
            "grant_keyword",
            EffectTiming.ON_PLACE_BASE,
            condition=_self_placed,
            target_kind="ally_minion",
            keyword=Keyword.REAWAKEN,
            duration="permanent",
            races_any=("BS",),
            card_types=(CardType.F_MINION,),
            official_effect="自分の種族「BS」を持つミニオン1体に［再起］を付与する。",
            official_timing="配置時",
            active_areas=(AreaType.BASE,),
        ),
    ))
    return card
