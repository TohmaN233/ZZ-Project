from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_04_02_04_01"
CORE_ID = "colorless_00_00_04_03"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _own_turn_in_field(source: CardInstance, state: Any, _ctx: Context) -> bool:
    return source.area is AreaType.FIELD and state.active is source.owner


def _no_op(_source: CardInstance, _state: Any, _ctx: Context) -> None:
    return None


def _has_core_in_base(source: CardInstance) -> bool:
    return any(
        mana.card.type is CardType.B_MINION and "コア" in mana.card.race_jp.split("|")
        for mana in source.owner.base
    )


def _resolve_alex(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    if _has_core_in_base(source):
        engine.draw(source.owner, 1)
        return
    add_to_base = getattr(engine, "add_card_from_outside_to_base", None)
    if add_to_base is None:
        raise RuntimeError("Engine.add_card_from_outside_to_base is required for Alex's Core effect")
    add_to_base(source.owner, CORE_ID, source=source, rested=True)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "［飛来］\n【召喚時】\n自分のベースに「コア」がある場合、自分はカードを1枚引く。"
        "自分のベースに「コア」がない場合、代わりに自分のベースに「コア」1つを置く。\n"
        "【自分のターン】\nこのミニオンは［コスト軽減］で何色としても数えられる。"
    )
    card.ability_en = (
        "Swoop\n[When Summoned]\nIf you have a Core in your Base, draw one card. If you do not, place one Core in your Base instead.\n"
        "[On Your Turn] This Minion can be counted as any color for Cost Reduction."
    )
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_SUMMON,
            fn=_resolve_alex,
            condition=_self_summoned,
            params={"place_outside_base_if_missing": CORE_ID},
            official_effect="自分のベースに「コア」がある場合、カードを1枚引く。ない場合、代わりに「コア」1つをベースに置く",
            official_timing="召喚時",
        ),
        EffectSpec(
            timing=EffectTiming.CONTINUOUS,
            fn=_no_op,
            condition=_own_turn_in_field,
            active_areas=(AreaType.FIELD,),
            params={"cost_reduction_counts_as_any_color": True},
            official_effect="このミニオンは［コスト軽減］で何色としても数えられる",
            official_timing="自分のターン",
        ),
    ))
    return card
