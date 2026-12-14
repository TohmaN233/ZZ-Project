from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming, build_effect
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context, mana_color_of
from zz.pc01 import _card_from_row


CARD_ID = "red_03_01_04_01"
EVOKER_RACE = "エヴォーカー"


def _has_red_evoker_mana(source: CardInstance) -> bool:
    return any(
        mana.area is AreaType.BASE
        and mana.card.type in (CardType.B_MINION, CardType.F_MINION)
        and mana_color_of(mana) is Color.RED
        and EVOKER_RACE in mana.card.race_jp.split("|")
        for mana in source.owner.base
    )


def _self_attacks_with_red_evoker_mana(
    source: CardInstance,
    state: Any,
    ctx: Context,
) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and state.active is source.owner
        and _has_red_evoker_mana(source)
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(build_effect(
        "block_life_gain_and_damage_reduction",
        EffectTiming.ON_ATTACK,
        condition=_self_attacks_with_red_evoker_mana,
        player_scope="opponent",
        official_effect=(
            "自分の種族「エヴォーカー」を持つ赤マナがある場合、このターン中、相手のプレイヤーと"
            "相手のフォース全てに「このライフは回復できず、ダメージを軽減できない。」を与える。"
        ),
        official_timing="アタック時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
