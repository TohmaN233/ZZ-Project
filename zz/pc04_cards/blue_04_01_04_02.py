from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_04_01_04_02"


def _own_costly_magic_used(source: CardInstance, state: Any, ctx: Context) -> bool:
    used = ctx.source
    return (
        source.area is AreaType.FIELD
        and state.active is source.owner
        and isinstance(used, CardInstance)
        and used.owner is source.owner
        and used.card.type is CardType.MAGIC
        and sum(used.card.cost.values()) >= 3
    )


def _heal_once(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    copies = [item for item in source.owner.field if item.area is AreaType.FIELD and item.card.id == CARD_ID]
    if copies and source.iid == min(item.iid for item in copies):
        engine.heal_target(source.owner, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CARD_USED,
            _heal_once,
            condition=_own_costly_magic_used,
            official_effect="自分が本来のコスト3以上のマジックを使用するたび、自分のライフを1回復する。この効果は重複しない。",
            official_timing="自分のターン",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
