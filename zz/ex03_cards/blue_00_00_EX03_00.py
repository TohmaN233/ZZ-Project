from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex03_helpers import is_self_placed_in_base, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_00_00_EX03_00"
GUSTAV_ID = "blue_00_01_EX03_00"
OUTSIDE_CARD_IDS = (GUSTAV_ID,)
LEVEL_UPGRADES = ((CARD_ID, "blue_00_00_EX03_01"),)


def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return is_self_placed_in_base(source, ctx)


def _add_gustav_and_upgrade(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    engine.add_card_from_outside_to_hand(source.owner, GUSTAV_ID)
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
    card.cannot_move = True
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_PLACE_BASE,
            _add_gustav_and_upgrade,
            condition=_self_placed,
            params={"obtained_from_outside": GUSTAV_ID},
            official_effect="「戦士グスタフ」1枚を手札に加える。その後、「硯 秀斗」をLv2にする。",
            official_timing="配置時",
            active_areas=(AreaType.BASE,),
        )
    )
    return card
