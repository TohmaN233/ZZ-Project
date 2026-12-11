from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_05_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _destroy_opponent_base_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(
        source.owner,
        "enemy_base",
        1,
        1,
        filter_fn=lambda target: target.card.type is CardType.F_MINION,
        source=source,
    )
    if targets:
        engine.destroy_target(targets[0], source=source)
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.ability_jp = (
        "このカードは種族『アルカナ』を持つ。\n"
        "【メイン】相手のベースにあるミニオン1体を破壊する。その後、このカードを除外する。"
    )
    card.ability_en = (
        "This card belongs to the Arcana class.\n[Main] Destroy one of your opponent's Minions in their Base. "
        "Then banish this card."
    )
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _destroy_opponent_base_minion,
            condition=_self_cast,
            target_kind="enemy_base",
            min_targets=1,
            max_targets=1,
            params={"card_type": "F_MINION"},
            official_effect="相手のベースにあるミニオン1体を破壊し、その後このカードを除外する。",
            official_timing="メイン",
        )
    )
    return card
