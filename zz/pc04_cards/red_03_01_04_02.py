from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_03_01_04_02"
BS_RACE = "BS"
SWITCH_RACE = "光導"
TRASH_MINION = "trash_minion"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _switched_by_zodiac_summon(
    source: CardInstance,
    _state: Any,
    ctx: Context,
) -> bool:
    return ctx.switch_source is source and source.area is AreaType.FIELD


def _return_bs_minion_from_trash(
    source: CardInstance,
    state: Any,
    _ctx: Context,
) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} return effect requires an Engine")
    targets = engine.select_target(
        source.owner,
        TRASH_MINION,
        1,
        1,
        filter_fn=lambda target: (
            target.card.type in (CardType.B_MINION, CardType.F_MINION)
            and BS_RACE in target.card.race_jp.split("|")
        ),
        source=source,
    )
    if targets:
        engine.add_to_hand(source.owner, targets[0], from_area=AreaType.TRASH)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    official_effect = (
        "自分のトラッシュにある、種族「BS」を持つミニオンカード1枚を手札に戻す。"
    )
    target_params = {
        "race": BS_RACE,
        "card_types": (CardType.B_MINION, CardType.F_MINION),
    }
    card.effects.extend((
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _return_bs_minion_from_trash,
            condition=_self_summoned,
            target_kind=TRASH_MINION,
            min_targets=1,
            max_targets=1,
            params=target_params,
            official_effect=official_effect,
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _return_bs_minion_from_trash,
            condition=_switched_by_zodiac_summon,
            target_kind=TRASH_MINION,
            min_targets=1,
            max_targets=1,
            params={
                **target_params,
                "ex02c_switch_races": (SWITCH_RACE,),
            },
            official_effect=official_effect,
            official_timing="スイッチ：「光導」",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
