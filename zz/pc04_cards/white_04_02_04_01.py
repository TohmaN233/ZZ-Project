from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_04_02_04_01"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _destroy_by_highest_force_life(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if targets:
        engine.destroy_target(targets[0], source=source)
    # This helper moves the resolving source only after all source clauses finish.
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。\n"
        "【メイン】\n相手のコストX以下のミニオン1体を破壊する。"
        "Xは最もライフが多い自分のフォースのライフと同じとする。その後、このカードを除外する。"
    )
    card.ability_en = (
        "This card is part of the Arcana class. [Main]\n"
        "Destroy one of your opponent's Minions with a total cost of X or less, where X is the current life of your Force with the most life. Then, banish this card."
    )
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_CAST_MAGIC,
        fn=_destroy_by_highest_force_life,
        condition=_self_cast,
        target_kind="enemy_minion",
        min_targets=1,
        max_targets=1,
        params={
            "card_types": (CardType.F_MINION, CardType.B_MINION),
            "max_cost_from_owner_highest_force_life": True,
            "protection_operation": "destroy",
        },
        official_effect=(
            "相手のコストX以下のミニオン1体を破壊する。"
            "Xは最もライフが多い自分のフォースのライフと同じとする。その後、このカードを除外する。"
        ),
        official_timing="メイン",
    ))
    return card
