from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import CardType, Color
from zz.ex03_helpers import has_race
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_03_02_EX04_00"
OFFICIAL = "自分のフィールド・ミニオンカードであるマナ1つを、フィールドにアクティブ状態で移動させる。自分の種族「仮面」を持つマナを移動した場合、青マナ1つをレスト状態でベースに置く。"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _movable_field_mana(engine: Any, owner: Any, card: CardInstance) -> bool:
    return card.card.type is CardType.F_MINION and engine.can_move_base_minion_to_field(owner, card)


def _move_then_maybe_place(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None:
        return
    targets = engine.select_target(
        source.owner,
        "ally_minion_base",
        1,
        1,
        filter_fn=lambda card: _movable_field_mana(engine, source.owner, card),
        source=source,
    )
    if not targets:
        return
    chosen = targets[0]
    masked = has_race(chosen, "仮面")
    engine.move_base_minion_to_field(source.owner, chosen, rested=False)
    if masked and chosen.area is not None:
        replace_iid = engine.select_base_replacement_iid(source.owner, source)
        engine.place_generated_colorless_mana(
            source.owner,
            replace_base_iid=replace_iid,
            rested=True,
            mana_color=Color.BLUE,
        )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    for timing in (EffectTiming.ON_CAST_MAGIC, EffectTiming.FLASH_ACTIVATED):
        card.effects.append(
            EffectSpec(
                timing,
                _move_then_maybe_place,
                condition=_self_cast,
                target_kind="ally_minion_base",
                min_targets=1,
                max_targets=1,
                params={
                    "card_type": CardType.F_MINION,
                    "exclude_tokens": True,
                },
                official_effect=OFFICIAL,
                official_timing="メイン／フラッシュ",
            )
        )
    return card
