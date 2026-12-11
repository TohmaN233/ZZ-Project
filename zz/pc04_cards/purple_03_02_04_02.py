from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_03_02_04_02"
ABILITY_JP = (
    "【メイン】／【フラッシュ】\n"
    "相手のミニオン1体を、相手が選んで破壊する。"
    "その後、自分のミニオン1体を、自分が選んで破壊する。"
)


def _destroy_opponent_choice(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    opponent = state.players[1 - state.players.index(source.owner)]
    targets = engine.select_target(
        opponent,
        "ally_minion",
        1,
        1,
        filter_fn=lambda target: target.card.type in (CardType.F_MINION, CardType.B_MINION),
        source=source,
    )
    if targets:
        engine.destroy_target(targets[0], source=source)


def _destroy_owner_choice(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(
        source.owner,
        "ally_minion",
        1,
        1,
        filter_fn=lambda target: target.card.type in (CardType.F_MINION, CardType.B_MINION),
        source=source,
    )
    if targets:
        engine.destroy_target(targets[0], source=source)


def _choice_effect(timing: EffectTiming, fn, *, opponent_chooses: bool) -> EffectSpec:
    params: dict[str, Any] = {
        "card_types": (CardType.F_MINION, CardType.B_MINION),
        "protection_operation": "destroy",
    }
    if opponent_chooses:
        params["target_chooser"] = "opponent"
    return EffectSpec(
        timing,
        fn,
        target_kind="ally_minion",
        min_targets=1,
        max_targets=1,
        params=params,
        official_effect=ABILITY_JP,
        official_timing="メイン／フラッシュ",
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    card.main_timing_ok = True
    card.flash_timing_ok = True
    for timing in (EffectTiming.ON_CAST_MAGIC, EffectTiming.FLASH_ACTIVATED):
        card.effects.extend(
            [
                _choice_effect(timing, _destroy_opponent_choice, opponent_chooses=True),
                _choice_effect(timing, _destroy_owner_choice, opponent_chooses=False),
            ]
        )
    return card
