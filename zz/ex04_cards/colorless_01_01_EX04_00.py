from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex04_helpers import register_retreat_rested
from zz.pc01 import _card_from_row


CARD_ID = "colorless_01_01_EX04_00"
OFFICIAL = "自分の手札にある種族「仮面」を持つ、緑または無色のカード1枚をデッキの下に戻す。そうした場合、自分はカードを1枚引く。"


def _self_retreated(source, _state, ctx) -> bool:
    return ctx.source is source and source.area is AreaType.BASE and source in source.owner.base


def _return_then_draw(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or source.area is not AreaType.BASE or source not in source.owner.base:
        return
    chosen = engine.select_target(source.owner, "hand_card", 0, 1, source=source)
    if not chosen:
        return
    engine.return_hand_card_to_deck_bottom(source.owner, chosen[0], source=source)
    engine.draw(source.owner, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.retreat_enters_rested = True
    register_retreat_rested(card)
    card.effects.append(
        EffectSpec(
            EffectTiming.MOVE_TO_BASE,
            _return_then_draw,
            condition=_self_retreated,
            target_kind="hand_card",
            min_targets=1,
            max_targets=1,
            params={
                "self_event_only": True,
                "race": "仮面",
                "colors_any": (Color.GREEN, Color.COLORLESS),
            },
            official_effect=OFFICIAL,
            official_timing="後退時",
            active_areas=(AreaType.BASE,),
        )
    )
    return card
