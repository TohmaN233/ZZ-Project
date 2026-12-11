from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex03_helpers import bless_bs_min_cost, configure_brave_card, mill_own_top, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_00_00_EX03_04"
_ONCE_FLAG = "turn:blue_00_00_EX03_04_mill"


def _host(source: CardInstance) -> CardInstance | None:
    if source.area is not AreaType.BLESSING:
        return None
    hosts = [host for host in source.owner.field if source in host.blessings]
    if len(hosts) != 1:
        return None
    return hosts[0]


def _can_mill(source: CardInstance, state: Any, ctx: Context) -> bool:
    host = _host(source)
    return (
        host is not None
        and ctx.source is host
        and state.active is host.owner
        and _ONCE_FLAG not in source.flags
        and bool(host.owner.deck)
    )


def _mill_and_refresh(source: CardInstance, state: Any, ctx: Context) -> None:
    if _ONCE_FLAG in source.flags:
        return
    host = _host(source) or (ctx.source if isinstance(ctx.source, CardInstance) else None)
    if host is None:
        return
    milled = mill_own_top(source, state, 5)
    if not milled:
        return
    source.flags.add(_ONCE_FLAG)
    if host.area is AreaType.FIELD and host in host.owner.field:
        require_engine(state, CARD_ID).refresh_target(host)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    configure_brave_card(card, row, bless_condition=bless_bs_min_cost(4))
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_ATTACK,
            _mill_and_refresh,
            condition=_can_mill,
            optional=True,
            params={"granted_by_blessing": True, "once_per_turn_flag": _ONCE_FLAG},
            official_effect="ターンに1回、自分のデッキを上から5枚破棄できる。そうした場合、このミニオンをアクティブにする。",
            official_timing="アタック時",
            active_areas=(AreaType.BLESSING,),
        )
    )
    return card
