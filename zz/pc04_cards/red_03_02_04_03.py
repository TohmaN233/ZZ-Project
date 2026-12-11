from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_03_02_04_03"
DRAGON_TOKEN_ID = "colorless_04_04_00_00"
COLORLESS_NONMINION_MANA = "ally_colorless_nonminion_mana"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _destroy_mana_and_create_dragon(
    source: CardInstance,
    state: Any,
    _ctx: Context,
) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(
        source.owner,
        COLORLESS_NONMINION_MANA,
        1,
        1,
        source=source,
    )
    if not targets:
        return
    target = targets[0]
    engine.destroy_target(target, source)
    if target.area.value == "base":
        return
    from zz.pc02 import DRAGON_TOKEN

    engine.create_tokens(
        source.owner,
        [DRAGON_TOKEN],
        source=source,
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【メイン】／【フラッシュ】\n"
        "自分のミニオンカードでない無色マナ1つを破壊する。そうした場合、"
        "「ドラゴン・トークン」1体を出す。"
    )
    card.ability_en = (
        "[Main] / [Flash]\n"
        "Destroy one of your colorless Mana that is not a Minion card. If you do, "
        "one Dragon Token enters your field."
    )
    card.main_timing_ok = True
    card.flash_timing_ok = True
    card.effects.append(EffectSpec(
        EffectTiming.ON_CAST_MAGIC,
        _destroy_mana_and_create_dragon,
        condition=_self_cast,
        target_kind=COLORLESS_NONMINION_MANA,
        min_targets=1,
        max_targets=1,
        params={"protection_operation": "destroy", "creates_one_field_minion": True},
        official_effect=(
            "自分のミニオンカードでない無色マナ1つを破壊する。そうした場合、"
            "「ドラゴン・トークン」1体を出す。"
        ),
        official_timing="メイン／フラッシュ",
    ))
    return card
