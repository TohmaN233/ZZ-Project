from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_03_02_04_01"
RESURRECTION_CARD_ID = "purple_06_02_04_00"
ABILITY_JP = (
    "このカードは種族「アルカナ」を持つ。\n"
    "【メイン】\n"
    "自分のミニオン1体を破壊できる。そうした場合、相手のフォース全てに1ダメージを与える。"
    "その後、このカードを除外して「スカルの第3魔法：リザレクション」1枚を手札に加える。"
)


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _sacrifice_and_fetch(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(
        source.owner,
        "ally_minion",
        0,
        1,
        filter_fn=lambda target: target.card.type in (CardType.F_MINION, CardType.B_MINION),
        source=source,
    )
    if not targets:
        return

    sacrificed = targets[0]
    engine.destroy_target(sacrificed, source=source)
    if sacrificed.area is AreaType.FIELD:
        return

    opponent = state.players[1 - state.players.index(source.owner)]
    for force in list(opponent.forces):
        if not force.destroyed:
            engine._damage_force(force, 1, source)
    engine.add_card_from_outside_to_hand(source.owner, RESURRECTION_CARD_ID)
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _sacrifice_and_fetch,
            condition=_self_cast,
            target_kind="ally_minion",
            min_targets=0,
            max_targets=1,
            optional=True,
            params={
                "card_types": (CardType.F_MINION, CardType.B_MINION),
                "protection_operation": "destroy",
            },
            official_effect=ABILITY_JP,
            official_timing="メイン",
        )
    )
    return card
