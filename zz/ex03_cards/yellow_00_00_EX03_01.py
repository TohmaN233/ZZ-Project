from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex03_helpers import is_self_placed_in_base, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_00_00_EX03_01"
ADDED_CARD_ID = "yellow_05_01_EX03_00"
OUTSIDE_CARD_IDS = (ADDED_CARD_ID,)
LEVEL_UPGRADES = ((CARD_ID, "yellow_00_00_EX03_02"),)



def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return is_self_placed_in_base(source, ctx)


def _on_place(source: CardInstance, state: Any, ctx: Context) -> None:
    if not is_self_placed_in_base(source, ctx):
        return
    engine = require_engine(state, CARD_ID)
    engine.add_card_from_outside_to_hand(source.owner, ADDED_CARD_ID)

    engine.apply_pc03_evolution(
        source=source,
        context=ctx,
        upgrades=LEVEL_UPGRADES,
        family_id=None,
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.deck_buildable = False
    card.cannot_move = True
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_PLACE_BASE,
            _on_place,
            condition=_self_placed,
            params={"obtained_from_outside": ADDED_CARD_ID},
            official_effect="「天使長ソフィア」1枚を手札に加える。その後、「クラッキー・レイ」をLv3にする。",
            official_timing="配置時",
            active_areas=(AreaType.BASE,),
        )
    )
    return card
