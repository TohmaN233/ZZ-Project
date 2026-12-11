from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_01_02_04_01"
ENTRY2_ID = "red_03_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _grant_bp_and_rush(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} cast effect requires an Engine")
    targets = engine.select_target(source.owner, "ally_minion", 1, 1, source=source)
    if not targets:
        return
    engine.modify_stat(targets[0], bp_delta=100, duration="permanent")
    engine.add_keyword(targets[0], Keyword.RUSH, duration="permanent")


def _banish_and_add_entry2(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} chain effect requires an Engine")
    engine.banish_resolving_magic(source)
    engine.add_card_from_outside_to_hand(source.owner, ENTRY2_ID)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。\n【メイン】\n"
        "自分の赤または無色のミニオン1体にBP+100と［襲撃］を付与する。その後、このカードを除外して"
        "「ケネスの第2魔法：ファイアボルト」1枚を手札に加える。"
    )
    card.ability_en = (
        "This card belongs to the Arcana class.\n[Main]\n"
        "Give one of your Red or Colorless Minions +100 BP and Rush. Then banish this card and add one of "
        "Kenneth's Spells, Entry 2: Firebolt to your hand."
    )
    card.effects.extend((
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _grant_bp_and_rush,
            condition=_self_cast,
            target_kind="ally_minion",
            min_targets=1,
            max_targets=1,
            params={"colors_any": (Color.RED, Color.COLORLESS), "card_types": (CardType.F_MINION,)},
            official_effect="自分の赤または無色のミニオン1体にBP+100と［襲撃］を付与する。",
            official_timing="メイン",
            active_areas=(AreaType.RESOLVING,),
        ),
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _banish_and_add_entry2,
            condition=_self_cast,
            params={"obtained_from_outside": ENTRY2_ID},
            official_effect="このカードを除外して「ケネスの第2魔法：ファイアボルト」1枚を手札に加える。",
            official_timing="メイン",
            active_areas=(AreaType.RESOLVING,),
        ),
    ))
    return card
