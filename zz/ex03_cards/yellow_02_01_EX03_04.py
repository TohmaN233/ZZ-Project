from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.ex03_helpers import destroyed_group, is_on_field, is_representative_destroy, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_02_01_EX03_04"
_COST = 2


def _matching_cost_two(source: CardInstance, ctx: Context) -> list[CardInstance]:
    return [
        target
        for target in destroyed_group(ctx)
        if isinstance(target, CardInstance)
        and target.owner is source.owner
        and target.card.type in (CardType.F_MINION, CardType.B_MINION)
        and sum(target.card.cost.values()) == _COST
    ]


def _own_cost_two_destroyed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    matching = _matching_cost_two(source, ctx)
    if not matching:
        return False
    if is_on_field(source):
        return is_representative_destroy(matching, ctx)
    return ctx.target is source and ctx.effect_source_area is AreaType.FIELD


def _draw_one(source: CardInstance, state: Any, _ctx: Context) -> None:
    require_engine(state, CARD_ID).draw(source.owner, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.deck_buildable = False
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_DESTROY,
            _draw_one,
            condition=_own_cost_two_destroyed,
            params={"destroy_group_once": True},
            official_effect="自分のコスト2のミニオンが1体以上破壊されるたび、自分はカードを1枚引く。",
            official_timing="常時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
