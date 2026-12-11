from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import CardType, Color
from zz.model import Card, CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_05_01_04_00"
EVOKER_RACE = "エヴォーカー"

_SLIME_BLOCK_TOKEN = Card(
    id="slime_block_token",
    name_jp="スライム・ブロック・トークン",
    name_en="Token Slime Block",
    type=CardType.F_MINION,
    is_token=True,
    cost={Color.COLORLESS: 1},
    printed_color=Color.COLORLESS,
    bp=300,
    dp=0,
    race_jp="モンスター",
)


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _create_slime_blocks(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    count = engine.field_spawn_count_from_base_race(source.owner, EVOKER_RACE)
    if count:
        engine.create_tokens(source.owner, [_SLIME_BLOCK_TOKEN] * count, source=source, count=count)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【召喚時】\n「スライム・ブロック・トークン」X体を出す。"
        "Xは自分の種族「エヴォーカー」を持つマナの数と同じとする。"
    )
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_create_slime_blocks,
        condition=_self_summoned,
        template_id="create_tokens",
        params={"amount_from_owner_base_race": EVOKER_RACE},
        official_effect=(
            "「スライム・ブロック・トークン」X体を出す。Xは自分の種族「エヴォーカー」を持つマナの数と同じとする。"
        ),
        official_timing="召喚時",
    ))
    return card
