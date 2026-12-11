from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_05_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _destroy_lowest_bp_and_banish(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    opponent = state.players[1 - state.players.index(source.owner)]
    minions = [
        target
        for target in opponent.field
        if target.area is AreaType.FIELD
        and target.card.type in (CardType.F_MINION, CardType.B_MINION)
    ]
    if minions:
        lowest_bp = min(engine.effective_bp(target) for target in minions)
        for target in minions:
            if engine.effective_bp(target) == lowest_bp:
                engine.destroy_target(target, source=source)
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。\n"
        "【メイン】\n相手の最もBPの低いミニオン全てを破壊する。その後、このカードを除外する。"
    )
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_CAST_MAGIC,
        fn=_destroy_lowest_bp_and_banish,
        condition=_self_cast,
        official_effect=(
            "相手の最もBPの低いミニオン全てを破壊する。その後、このカードを除外する。"
        ),
        official_timing="メイン",
        active_areas=(AreaType.RESOLVING,),
    ))
    return card
