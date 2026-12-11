from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_05_01_04_00"
EVOKER_RACE = "エヴォーカー"


def _red_evoker_mana_count(source: CardInstance, state: Any) -> int:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    return sum(
        mana.area is AreaType.BASE
        and mana.card.type in (CardType.B_MINION, CardType.F_MINION)
        and EVOKER_RACE in mana.card.race_jp.split("|")
        and engine._mana_color_of(mana) is Color.RED
        for mana in source.owner.base
    )


def _self_summoned_with_red_evoker(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and _red_evoker_mana_count(source, state) > 0
    )


def _reduce_one_enemy_bp(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    count = _red_evoker_mana_count(source, state)
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if targets:
        engine.modify_stat(targets[0], bp_delta=-100 * count, duration="permanent")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_reduce_one_enemy_bp,
        condition=_self_summoned_with_red_evoker,
        target_kind="enemy_minion",
        min_targets=1,
        max_targets=1,
        official_effect=(
            "自分の種族「エヴォーカー」を持つ赤マナがある場合、相手のミニオン1体にBP-Xを付与する。"
            "Xは自分の種族「エヴォーカー」を持つ赤マナの数×100とする。"
        ),
        official_timing="召喚時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
