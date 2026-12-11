from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_04_02_04_00"
EVOKER_RACE = "エヴォーカー"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _locks_own_cost(source: CardInstance, target: CardInstance, _state: Any) -> bool:
    return source is target and target.card.id == CARD_ID


def _resolve_monotony(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if targets:
        engine.banish_target(targets[0], source=source)
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。このカードのコストは変動しない。\n"
        "【メイン】\n相手のDPがX以下のミニオン1体を除外する。Xは自分の種族「エヴォーカー」を持つマナの数と同じとする。"
        "その後、このカードを除外する。"
    )
    card.ability_en = (
        "This card is part of the Arcana class.\nThis card's cost cannot be changed.\n"
        "[Main]\nBanish one of your opponent's Minions with DP X or lower, where X is the number of Evoker Mana in your Base. "
        "Then banish this card."
    )
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    # The Engine must check the target card's own lock before applying any modifiers.
    card.cost_lock = _locks_own_cost
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_CAST_MAGIC,
        fn=_resolve_monotony,
        condition=_self_cast,
        target_kind="enemy_minion",
        min_targets=1,
        max_targets=1,
        params={"max_dp_from_owner_base_race": EVOKER_RACE},
        official_effect=(
            "相手のDPがX以下のミニオン1体を除外する。Xは自分の種族「エヴォーカー」を持つマナの数と同じとする。"
            "その後、このカードを除外する。"
        ),
        official_timing="メイン",
    ))
    return card
