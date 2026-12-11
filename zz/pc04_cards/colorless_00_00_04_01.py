from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_00_00_04_01"
SPELL_ID = "colorless_04_02_04_00"
LEVEL_UPGRADES = ((CARD_ID, "colorless_00_00_04_02"),)


def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _add_spell_and_upgrade(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} placement requires an Engine")
    if source.area is not AreaType.BASE:
        raise RuntimeError(f"{CARD_ID} placement resolved outside Base: {source.area!r}")
    engine.add_card_from_outside_to_hand(source.owner, SPELL_ID)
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
        "《ベース》\n【配置時】\n「エマの第2魔法：ボーリング」1枚を手札に加える。"
        "その後、「天才魔術師」エマをLv3にする。\n"
        "《ベース》\nこのマナは移動できない。"
    )
    card.cannot_move = True
    card.deck_buildable = False
    card.effects.append(EffectSpec(
        EffectTiming.ON_PLACE_BASE,
        _add_spell_and_upgrade,
        condition=_self_placed,
        official_effect=(
            "「エマの第2魔法：ボーリング」1枚を手札に加える。"
            "その後、「天才魔術師」エマをLv3にする。"
        ),
        official_timing="配置時",
        active_areas=(AreaType.BASE,),
    ))
    return card
