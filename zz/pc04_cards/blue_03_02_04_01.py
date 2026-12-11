from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_03_02_04_01"
ENTRY_3_ID = "blue_05_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _move_two_small_minions(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(
        source.owner, "enemy_minion", 2, 2,
        filter_fn=lambda target: sum(target.card.cost.values()) <= 4,
        source=source,
    )
    for target in targets:
        engine.move_target_to_base_asking_owner(target, rested=True, source=source)


def _add_entry_3_and_banish(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    choices = engine.select_target(
        source.owner, "outside_card", 1, 1,
        filter_fn=lambda card: card.id == ENTRY_3_ID,
        source=source,
    )
    if len(choices) != 1:
        raise RuntimeError(f"{CARD_ID} expected its named Entry 3 Magic")
    engine.add_card_from_outside_to_hand(source.owner, ENTRY_3_ID)
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.deck_buildable = False
    card.ability_jp = (
        "このカードは種族『アルカナ』を持つ。\n"
        "【メイン】相手のコスト4以下のミニオン2体をレスト状態でベースに移動させる。"
        "その後、このカードを除外して『マリンの第3魔法：キャンセル』1枚を手札に加える。"
    )
    card.ability_en = (
        "This card belongs to the Arcana class.\n[Main] Move two of your opponent's Minions with a cost of 4 or lower "
        "into their Base in the Rest State. Then banish this card and add one \"Marlene's Spells, Entry 3: Negation\" to your hand."
    )
    card.effects.extend(
        [
            EffectSpec(
                EffectTiming.ON_CAST_MAGIC,
                _move_two_small_minions,
                condition=_self_cast,
                target_kind="enemy_minion",
                min_targets=2,
                max_targets=2,
                params={"max_cost": 4, "moves_targets_to_base": True},
                official_effect="相手のコスト4以下のミニオン2体をレスト状態でベースに移動させる。",
                official_timing="メイン",
            ),
            EffectSpec(
                EffectTiming.ON_CAST_MAGIC,
                _add_entry_3_and_banish,
                condition=_self_cast,
                target_kind="outside_card",
                params={"outside_card_ids": [ENTRY_3_ID]},
                official_effect="このカードを除外して『マリンの第3魔法：キャンセル』1枚を手札に加える。",
                official_timing="メイン",
            ),
        ]
    )
    return card
