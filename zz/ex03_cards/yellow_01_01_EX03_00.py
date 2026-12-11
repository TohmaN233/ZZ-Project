from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import convert_colorless_mana_to_chosen_color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_01_01_EX03_00"
_MANA_COLORS = (Color.RED, Color.WHITE, Color.PURPLE)


def _self_retreated(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _recolor_colorless_mana(source: CardInstance, state: Any, _ctx: Context) -> None:
    convert_colorless_mana_to_chosen_color(source, state, allowed_colors=_MANA_COLORS)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.retreat_enters_rested = True
    card.effects.append(
        EffectSpec(
            EffectTiming.MOVE_TO_BASE,
            _recolor_colorless_mana,
            condition=_self_retreated,
            target_kind="ally_colorless_nonminion_mana",
            min_targets=1,
            max_targets=1,
            params={"choose_mana_color": True, "allowed_mana_colors": _MANA_COLORS},
            official_effect="自分のミニオンカードでない無色マナ1つを、赤か白か紫のマナに変更する。",
            official_timing="後退時",
            active_areas=(AreaType.BASE,),
        )
    )
    return card
