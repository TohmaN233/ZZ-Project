from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_05_01_04_00"
EVOKER_RACE = "エヴォーカー"


def _has_green_evoker_mana(source: CardInstance, state: Any) -> bool:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    return any(
        mana.area is AreaType.BASE
        and mana.card.type in (CardType.B_MINION, CardType.F_MINION)
        and EVOKER_RACE in mana.card.race_jp.split("|")
        and engine._mana_color_of(mana) is Color.GREEN
        for mana in source.owner.base
    )


def _self_summoned_with_green_evoker(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and _has_green_evoker_mana(source, state)
    )


def _rest_and_lock_target(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion_or_force", 1, 1, source=source)
    if targets:
        engine.rest_target(targets[0])
        engine.prevent_activation_until_next_standby_end(targets[0])


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_rest_and_lock_target,
        condition=_self_summoned_with_green_evoker,
        target_kind="enemy_minion_or_force",
        min_targets=1,
        max_targets=1,
        official_effect=(
            "自分のベースに種族「エヴォーカー」を持つ緑マナがある場合、相手のミニオン1体か相手のフォース1つをレストする。"
            "それは次の相手のスタンバイフェイズ終了時までアクティブにならない。"
        ),
        official_timing="召喚時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
