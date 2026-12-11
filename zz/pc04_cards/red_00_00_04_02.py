from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_00_00_04_02"
BLADRA_ID = "red_00_01_04_00"
LEVEL_UPGRADES = ((CARD_ID, "red_00_00_04_03"),)
ABILITY_JP = (
    "《ベース》【配置時】「ブレイドラ」1枚を手札に加える。その後、「馬神 弾」をLv2にする。\n"
    "《ベース》このマナは移動できない。"
)
ABILITY_EN = (
    "<Base> [When Placed] Add one Bladra to your hand. Then, level up Dan Bashin to Lv. 2.\n"
    "<Base> This Minion cannot move."
)


def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.BASE


def _add_bladra_and_upgrade(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.add_card_from_outside_to_hand(source.owner, BLADRA_ID)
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
    card.ability_jp = ABILITY_JP
    card.ability_en = ABILITY_EN
    card.cannot_move = True
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_PLACE_BASE,
            _add_bladra_and_upgrade,
            condition=_self_placed,
            params={"obtained_from_outside": BLADRA_ID},
            official_effect=(
                "「ブレイドラ」1枚を手札に加える。その後、「馬神 弾」をLv2にする。"
            ),
            official_timing="配置時",
            active_areas=(AreaType.BASE,),
        )
    )
    return card
