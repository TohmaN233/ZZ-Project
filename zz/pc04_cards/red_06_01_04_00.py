from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color, Keyword
from zz.model import Card, CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_06_01_04_00"
EVOKER_RACE = "エヴォーカー"

_M_GOLEM_TOKEN = Card(
    id="m_golem_token",
    name_jp="M・ゴレイム・トークン",
    name_en="Token Golem M",
    type=CardType.F_MINION,
    cost={Color.RED: 4},
    printed_color=Color.RED,
    bp=500,
    dp=1,
    race_jp="ゴレイム",
    keywords=[Keyword.RUSH],
    is_token=True,
)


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


def _self_summoned_with_two_evokers(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and _red_evoker_mana_count(source, state) >= 2
    )


def _create_m_golem(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.create_tokens(source.owner, [_M_GOLEM_TOKEN], source=source, count=1)


def _other_own_red_or_neutral_minion_aura(
    source: CardInstance,
    target: CardInstance,
    state: Any,
) -> tuple[int, int]:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} aura requires an Engine")
    if (
        source.area is AreaType.FIELD
        and state.active is source.owner
        and target.area is AreaType.FIELD
        and target.owner is source.owner
        and target is not source
        and target.card.type in (CardType.F_MINION, CardType.B_MINION)
        and engine._card_color(target.card) in (Color.RED, Color.COLORLESS)
    ):
        return 200, 1
    return 0, 0


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【召喚時】\n"
        "自分の種族「エヴォーカー」を持つ赤マナが2つ以上ある場合、"
        "「M・ゴレイム・トークン」1体を出す。\n"
        "【自分のターン】\n"
        "他の自分の赤または無色のミニオン全てをBP+200/DP+1する。"
    )
    card.stat_aura = _other_own_red_or_neutral_minion_aura
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_create_m_golem,
        condition=_self_summoned_with_two_evokers,
        template_id="create_tokens",
        params={"amount": 1},
        official_effect="赤の種族「エヴォーカー」を持つマナが2つ以上ある場合、「M・ゴレイム・トークン」1体を出す。",
        official_timing="召喚時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
