from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_00_01_04_00"
CORE_TARGET = "ally_colorless_nonminion_mana"


def _self_blocks(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _cannot_move_on_owner_turn(source: CardInstance, target: CardInstance, action: str, state: Any) -> bool:
    return source is target and action == "move" and state.active is source.owner


def _convert_to_core(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, CORE_TARGET, 1, 1, source=source)
    if targets:
        engine.convert_mana_to_core(source.owner, targets[0], source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【ブロック時】\n自分のミニオンカードでない無色マナ1つを「コア」に変更する。\n"
        "【自分のターン】\nこのミニオンは移動できない。"
    )
    card.action_restriction = _cannot_move_on_owner_turn
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_BLOCK,
        fn=_convert_to_core,
        condition=_self_blocks,
        target_kind=CORE_TARGET,
        min_targets=1,
        max_targets=1,
        official_effect="自分のミニオンカードでない無色マナ1つを「コア」に変更する。",
        official_timing="ブロック時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
