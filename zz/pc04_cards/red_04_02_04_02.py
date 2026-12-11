from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_04_02_04_02"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _buff_own_tokens_and_banish(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    for target in list(source.owner.field):
        if (
            target.area is AreaType.FIELD
            and target.card.type in (CardType.F_MINION, CardType.B_MINION)
            and target.card.is_token
        ):
            engine.modify_stat(target, bp_delta=100, dp_delta=1, duration="permanent")
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_CAST_MAGIC,
        fn=_buff_own_tokens_and_banish,
        condition=_self_cast,
        official_effect=(
            "自分のミニオン・トークン全てにBP+100/DP+1を付与する。その後、このカードを除外する。"
        ),
        official_timing="メイン",
        active_areas=(AreaType.RESOLVING,),
    ))
    return card
