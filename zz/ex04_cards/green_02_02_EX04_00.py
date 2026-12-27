from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.ex04_helpers import register_trash_return_on_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_02_02_EX04_00"
OFFICIAL = "相手のミニオン1体か相手のフォース1つをレストする。"
TRASH = "自分のミニオンが変身するたび、このカードを手札に戻す。この効果は重複しない。"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _rest(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None:
        return
    targets = engine.select_target(source.owner, "enemy_minion_or_force", 1, 1, source=source)
    for target in targets:
        engine.rest_target(target)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    for timing in (EffectTiming.ON_CAST_MAGIC, EffectTiming.FLASH_ACTIVATED):
        card.effects.append(
            EffectSpec(
                timing,
                _rest,
                condition=_self_cast,
                target_kind="enemy_minion_or_force",
                params={"protection_operation": "rest"},
                official_effect=OFFICIAL,
                official_timing="メイン／フラッシュ",
            )
        )
    register_trash_return_on_morph(card, official_effect=TRASH)
    return card
