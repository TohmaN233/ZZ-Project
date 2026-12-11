from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.pc01 import _card_from_row


CARD_ID = "blue_03_01_04_01"
COST_ZERO_FLAG = "turn:pc04_next_blue_arcana_magic_zero_cost"


def _self_source(source, state, ctx) -> bool:
    return ctx.source is source


def _grant_next_arcana_cost_zero(source, state, ctx) -> None:
    source.owner.flags.add(COST_ZERO_FLAG)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_SUMMON,
        fn=_grant_next_arcana_cost_zero,
        condition=_self_source,
        official_effect="このターン、次に使用する自分の青の種族「アルカナ」を持つマジックカードのコストを0にする",
        official_timing="召喚時",
    ))
    return card
