from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_00_00_04_03"
DRAGON_ID = "red_06_01_04_01"
LEVEL_UPGRADES = (
    (CARD_ID, "red_00_00_04_04"),
)


def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.BASE


def _add_dragon_and_upgrade(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} placement requires an Engine")
    engine.add_card_from_outside_to_hand(source.owner, DRAGON_ID)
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
    card.ability_jp = (
        "《ベース》\n【配置時】\n"
        "「太陽龍ジーク・アポロドラゴン」1枚を手札に加える。その後、「馬神 弾」をLv3にする。\n"
        "《ベース》\nこのマナは移動できない。"
    )
    card.ability_en = (
        "<Base> [When Placed]\nAdd one The SunDragon Sieg-Apollodragon to your hand. "
        "Then, level up Dan Bashin to Lv. 3.\n<Base>\nThis Minion cannot move."
    )
    card.cannot_move = True
    card.effects.append(EffectSpec(
        EffectTiming.ON_PLACE_BASE,
        _add_dragon_and_upgrade,
        condition=_self_placed,
        params={"obtained_from_outside": DRAGON_ID},
        official_effect=(
            "「太陽龍ジーク・アポロドラゴン」1枚を手札に加える。その後、「馬神 弾」をLv3にする。"
        ),
        official_timing="配置時",
        active_areas=(AreaType.BASE,),
    ))
    return card
