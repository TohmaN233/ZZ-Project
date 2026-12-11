from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_02_01_04_00"


def _own_magic_used(source: CardInstance, _state: Any, ctx: Context) -> bool:
    used = ctx.source
    return (
        source.area is AreaType.FIELD
        and source in source.owner.field
        and ctx.controller is source.owner
        and isinstance(used, CardInstance)
        and used.owner is source.owner
        and used.card.type is CardType.MAGIC
    )


def _gain_bp_for_magic(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.modify_stat(source, bp_delta=100, duration="permanent")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = "【常時】\n自分がマジックを使用するたび、このミニオンにBP+100を付与する。"
    card.ability_en = "[Passive] Whenever you use a Magic card, this Minion receives +100 BP."
    card.effects.append(EffectSpec(
        EffectTiming.ON_CARD_USED,
        _gain_bp_for_magic,
        condition=_own_magic_used,
        official_effect="自分がマジックを使用するたび、このミニオンにBP+100を付与する。",
        official_timing="常時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
