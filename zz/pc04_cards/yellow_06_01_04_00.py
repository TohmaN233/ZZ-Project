from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_06_01_04_00"


def _yellow_evoker_mana_count(owner: Any, engine: Any) -> int:
    return sum(
        1
        for mana in owner.base
        if "エヴォーカー" in mana.card.race_jp.split("|")
        and engine._mana_color_of(mana) is Color.YELLOW
    )


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _put_eligible_minion_from_hand(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    maximum_cost = _yellow_evoker_mana_count(source.owner, engine)
    chosen = engine.select_target(
        source.owner,
        "hand_field_minion",
        0,
        1,
        filter_fn=lambda target: (
            target.card.type is CardType.F_MINION
            and sum(target.card.cost.values()) <= maximum_cost
        ),
        source=source,
    )
    if chosen:
        engine.put_field_minion_from_hand(source.owner, chosen[0], rested=False)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            timing=EffectTiming.ON_SUMMON,
            fn=_put_eligible_minion_from_hand,
            condition=_self_summoned,
            target_kind="hand_field_minion",
            min_targets=0,
            max_targets=1,
            optional=True,
            params={"card_type": "F_MINION", "max_cost_from_owner_base_race_color": ("エヴォーカー", Color.YELLOW),
                    "puts_targets_on_field": True, "field_entry_source_area": "hand"},
            official_effect="自分の手札にある、本来のコストがX以下のフィールド・ミニオンカード1枚を出すことができる。Xは自分の種族「エヴォーカー」を持つ黄マナの数と同じとする。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
