from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming, build_effect
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_03_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = "【フラッシュ】\nこのターン中、自分の種族「BS」を持つミニオン1体はブロックされない。"
    card.main_timing_ok = False
    card.flash_timing_ok = True
    card.effects.append(build_effect(
        "grant_unblockable",
        EffectTiming.ON_CAST_MAGIC,
        condition=_self_cast,
        target_kind="ally_minion",
        min_targets=1,
        max_targets=1,
        race="BS",
        official_effect="このターン中、自分の種族「BS」を持つミニオン1体はブロックされない。",
        official_timing="フラッシュ",
    ))
    return card
