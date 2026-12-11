from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_10_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _locks_own_cost(source: CardInstance, target: CardInstance, _state: Any) -> bool:
    return source is target and target.card.id == CARD_ID


def _draw_activate_and_banish(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.draw(source.owner, max(0, 10 - len(source.owner.hand)))
    activate_all = getattr(engine, "activate_all_minions_and_mana", None)
    if activate_all is None:
        raise RuntimeError("Engine.activate_all_minions_and_mana is required for Encore")
    activate_all(source.owner, source=source)
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。このカードのコストは変動しない。\n"
        "【メイン】\n自分の手札が10枚になるようにカードを引く。"
        "その後、自分のミニオン全てと自分のマナ全てをアクティブにする。"
        "その後、このカードを除外する。"
    )
    card.ability_en = (
        "This card is part of the Arcana class.\nThis card's cost cannot be changed.\n[Main] Draw until you have ten cards. "
        "Then all your Minions and Mana become Active. Then banish this card."
    )
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.main_timing_ok = True
    card.flash_timing_ok = False
    # The Engine must check the target card's own lock before applying any modifiers.
    card.cost_lock = _locks_own_cost
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_CAST_MAGIC,
        fn=_draw_activate_and_banish,
        condition=_self_cast,
        official_effect=(
            "自分の手札が10枚になるようにカードを引く。その後、自分のミニオン全てと自分のマナ全てをアクティブにする。"
            "その後、このカードを除外する。"
        ),
        official_timing="メイン",
    ))
    return card
