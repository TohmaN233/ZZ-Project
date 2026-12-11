from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_02_01_04_03"
BS_RACE = "BS"
COLORLESS_NONMINION_MANA = "ally_colorless_nonminion_mana"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _has_bs_mana(source: CardInstance) -> bool:
    return any(
        mana.area is AreaType.BASE
        and mana.card.type in (CardType.B_MINION, CardType.F_MINION)
        and BS_RACE in mana.card.race_jp.split("|")
        for mana in source.owner.base
    )


def _self_attacks_with_bs_mana(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and state.active is source.owner
        and _has_bs_mana(source)
    )


def _convert_mana_to_core(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} Core conversion requires an Engine")
    targets = engine.select_target(
        source.owner,
        COLORLESS_NONMINION_MANA,
        1,
        1,
        source=source,
    )
    if targets:
        engine.convert_mana_to_core(source.owner, targets[0], source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend((
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _convert_mana_to_core,
            condition=_self_summoned,
            target_kind=COLORLESS_NONMINION_MANA,
            min_targets=1,
            max_targets=1,
            params={"converted_to": "colorless_00_00_04_03"},
            official_effect="自分のミニオンカードでない無色マナ1つを「コア」に変更する。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        ),
        build_effect(
            "force_block",
            EffectTiming.ON_ATTACK,
            condition=_self_attacks_with_bs_mana,
            target_kind=None,
            official_effect="自分の種族「BS」を持つマナがある場合、相手は必ずブロックする。",
            official_timing="アタック時",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
