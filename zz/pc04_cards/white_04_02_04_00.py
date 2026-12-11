from __future__ import annotations

from typing import Any

from zz.effects import TEAM_ARMOR_FLAG, EffectSpec, EffectTiming
from zz.enums import CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_04_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _protect_all_minions(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    for zone in (source.owner.field, source.owner.base):
        for target in list(zone):
            if target.card.type not in (CardType.F_MINION, CardType.B_MINION):
                continue
            engine.apply_status_flag(target, TEAM_ARMOR_FLAG, "buff")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【メイン】／【フラッシュ】\nこのターン中、自分のミニオン全てに"
        "「このミニオンは相手の効果で選択できず、相手の効果で破壊されない。」を与える。"
    )
    card.main_timing_ok = True
    card.flash_timing_ok = True
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_CAST_MAGIC,
        fn=_protect_all_minions,
        condition=_self_cast,
        official_effect=(
            "このターン中、自分のミニオン全てに"
            "「このミニオンは相手の効果で選択できず、相手の効果で破壊されない。」を与える。"
        ),
        official_timing="メイン／フラッシュ",
    ))
    return card
