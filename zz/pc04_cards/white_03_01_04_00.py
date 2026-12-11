from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_03_01_04_00"


def _self_event(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _draw_one(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.draw(source.owner, 1)


def _discard_one(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    choices = engine.select_target(source.owner, "hand_card", 1, 1, source=source)
    if choices:
        engine.discard_from_hand(source.owner, choices[0])


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = "【召喚時】&【加護時】\n自分はカードを1枚引く。その後、自分の手札1枚を破棄する。"
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_SUMMON,
            fn=_discard_one,
            pre_target_fn=_draw_one,
            condition=_self_event,
            target_kind="hand_card",
            min_targets=1,
            max_targets=1,
            official_effect="自分はカードを1枚引く。その後、自分の手札1枚を破棄する。",
            official_timing="召喚時",
        ),
        EffectSpec(
            timing=EffectTiming.ON_BLESS,
            fn=_discard_one,
            pre_target_fn=_draw_one,
            condition=_self_event,
            target_kind="hand_card",
            min_targets=1,
            max_targets=1,
            official_effect="自分はカードを1枚引く。その後、自分の手札1枚を破棄する。",
            official_timing="加護時",
        ),
    ))
    return card
