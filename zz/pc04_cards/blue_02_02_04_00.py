from __future__ import annotations

from typing import Any

from zz.enums import Color
from zz.effects import EffectSpec, EffectTiming
from zz.pc01 import _card_from_row


CARD_ID = "blue_02_02_04_00"
ENTRY3 = "blue_03_02_04_00"


def _move_minion_and_place_blue_mana(source, state, ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None:
        return
    targets = engine.select_target(source.owner, "ally_minion_base", source=source)
    if not targets:
        return
    minion = targets[0]
    if not engine.can_move_base_minion_to_field(source.owner, minion):
        return
    engine.move_base_minion_to_field(source.owner, minion, rested=False)
    replace_iid = engine.select_base_replacement_iid(source.owner, source)
    engine.place_generated_colorless_mana(
        source.owner,
        replace_base_iid=replace_iid,
        rested=True,
        mana_color=Color.BLUE,
    )


def _banish_and_add_bubble_shield(source, state, ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None:
        return
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, ENTRY3)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_move_minion_and_place_blue_mana,
            target_kind="ally_minion_base",
            min_targets=1,
            max_targets=1,
            params={
                "card_types": ("b_minion", "f_minion"),
                "max_cost": 6,
            },
            official_effect="自分のコスト6以下のミニオンカードであるマナ1つをアクティブ状態でフィールドに移動させ、そうした場合、青マナ1つをレスト状態でベースに置く",
            official_timing="メイン",
        ),
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_banish_and_add_bubble_shield,
            official_effect="このカードを除外して「クーの第3魔法：バブルシールド」1枚を手札に加える",
            official_timing="メイン",
        ),
    ))
    return card
