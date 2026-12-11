from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.ex03_helpers import has_core_blessing, is_on_field, look_top_n_pick_to_hand, return_trash_magic_to_hand
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_03_01_EX03_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _is_yellow_magic(card: CardInstance, state: Any) -> bool:
    engine = getattr(state, "engine", None)
    return (
        engine is not None
        and card.card.type is CardType.MAGIC
        and engine._card_color(card.card) is Color.YELLOW
    )


def _look_top_three(source: CardInstance, state: Any, _ctx: Context) -> None:
    look_top_n_pick_to_hand(
        source,
        state,
        top_n=3,
        target_kind="top3_card",
        filter_fn=lambda card: _is_yellow_magic(card, state),
        optional=False,
    )


def _attacks_with_core(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and state.active is source.owner
        and is_on_field(source)
        and has_core_blessing(source)
    )


def _return_yellow_magic(source: CardInstance, state: Any, _ctx: Context) -> None:
    if not has_core_blessing(source):
        return
    return_trash_magic_to_hand(source, state, color=Color.YELLOW)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _look_top_three,
                condition=_self_summoned,
                target_kind="top3_card",
                min_targets=1,
                max_targets=1,
                params={"card_type": CardType.MAGIC, "color": Color.YELLOW},
                official_effect="自分のデッキを上から3枚見て、その中の黄のマジックカード1枚を公開して手札に加える。残りをランダムにデッキの下に戻す。",
                official_timing="召喚時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _return_yellow_magic,
                condition=_attacks_with_core,
                target_kind="trash_magic",
                min_targets=1,
                max_targets=1,
                params={"card_type": CardType.MAGIC, "color": Color.YELLOW},
                official_effect="このミニオンに「コア」が付与されている場合、自分のトラッシュにある黄のマジックカード1枚を手札に戻す。",
                official_timing="アタック時",
                official_condition="このミニオンに「コア」が付与されている場合",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
