from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_04_01_04_01"
EVOKER_RACE = "エヴォーカー"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _activate_evoker_mana(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(
        source.owner,
        "ally_base",
        1,
        1,
        filter_fn=lambda target: (
            target.area is AreaType.BASE
            and target.card.type in (CardType.B_MINION, CardType.F_MINION)
            and EVOKER_RACE in target.card.race_jp.split("|")
        ),
        source=source,
    )
    if targets:
        engine.refresh_target(targets[0])


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_activate_evoker_mana,
        condition=_self_summoned,
        target_kind="ally_base",
        min_targets=1,
        max_targets=1,
        params={"card_types": ("b_minion", "f_minion"), "race": EVOKER_RACE},
        official_effect="自分の種族「エヴォーカー」を持つミニオン・マナ1つをアクティブにする。",
        official_timing="召喚時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
