from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_06_02_04_00"


def _put_two_minions_from_hand(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "hand_field_minion", 2, 2, source=source)
    for target in targets:
        engine.put_field_minion_from_hand(source.owner, target, rested=False)
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。\n"
        "【メイン】\n"
        "自分の手札にある本来のコストが4以下の、黄または無色のフィールド・ミニオンカード2枚を出す。その後、このカードを除外する。"
    )
    card.effects.append(
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_put_two_minions_from_hand,
            target_kind="hand_field_minion",
            min_targets=2,
            max_targets=2,
            params={
                "card_type": "F_MINION",
                "colors_any": ("YELLOW", "COLORLESS"),
                "max_cost": 4,
                "exclude_tokens": True,
                "puts_targets_on_field": True,
                "field_entry_source_area": "hand",
            },
            official_effect="自分の手札にある本来のコストが4以下の、黄または無色のフィールド・ミニオンカード2枚を出す。その後、このカードを除外する。",
            official_timing="メイン",
            active_areas=(AreaType.RESOLVING,),
        )
    )
    return card
