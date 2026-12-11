from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_03_02_04_04"
ENTRY3_ID = "red_04_02_04_02"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _copy_own_token(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} copy effect requires an Engine")
    targets = engine.select_target(
        source.owner,
        "ally_minion",
        1,
        1,
        filter_fn=lambda target: (
            target.area is AreaType.FIELD
            and target.card.type is CardType.F_MINION
            and target.card.is_token
        ),
        source=source,
    )
    if targets:
        engine.create_tokens(source.owner, [targets[0].card], source=source)


def _banish_and_add_alteration(
    source: CardInstance,
    state: Any,
    _ctx: Context,
) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} outside-card effect requires an Engine")
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, ENTRY3_ID)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.effects.extend((
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _copy_own_token,
            condition=_self_cast,
            target_kind="ally_minion",
            min_targets=1,
            max_targets=1,
            params={
                "card_types": (CardType.F_MINION,),
                "requires_token": True,
                "creates_one_field_minion": True,
            },
            official_effect="自分のミニオン・トークン1体と同じミニオン1体を出す。",
            official_timing="メイン",
        ),
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _banish_and_add_alteration,
            condition=_self_cast,
            params={"obtained_from_outside": ENTRY3_ID},
            official_effect=(
                "その後、このカードを除外して「マッドの第3魔法：アルター」1枚を手札に加える。"
            ),
            official_timing="メイン",
        ),
    ))
    return card
