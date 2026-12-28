from __future__ import annotations

from typing import Any

from zz.card_identity import explicitly_equivalent_card_ids
from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "purple_03_01_EX04_00"
DESTROY_TEXT = "自分はカードを1枚引く。このターン終了時、自分のトラッシュにある「クレイドール・ドーパント」1枚を手札に戻す。"
FLAG_PREFIX = "turn:ex04_claydoll_return:"


def _self_destroyed(source, _state, ctx) -> bool:
    return isinstance(ctx.target, CardInstance) and ctx.target is source


def _draw_and_mark(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None:
        return
    engine.draw(source.owner, 1)
    source.owner.flags.add(f"{FLAG_PREFIX}{state.turn}:{source.iid}")


def _pending_return(source, state, _ctx) -> bool:
    owner = source.owner
    return f"{FLAG_PREFIX}{state.turn}:{source.iid}" in owner.flags and any(
        ci.area is AreaType.TRASH and explicitly_equivalent_card_ids(ci.card.id, source.card.id)
        for ci in owner.trash
    )


def _return_self(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    owner = source.owner
    flag = f"{FLAG_PREFIX}{state.turn}:{source.iid}"
    if engine is None or flag not in owner.flags:
        return
    owner.flags.discard(flag)
    copies = [
        ci for ci in list(owner.trash)
        if ci.area is AreaType.TRASH and explicitly_equivalent_card_ids(ci.card.id, source.card.id)
    ]
    if copies:
        engine.add_to_hand(owner, copies[0], from_area=AreaType.TRASH)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend(
        [
            EffectSpec(
                EffectTiming.ON_DESTROY,
                _draw_and_mark,
                condition=_self_destroyed,
                official_effect=DESTROY_TEXT,
                official_timing="破壊時",
            ),
            EffectSpec(
                EffectTiming.TURN_END,
                _return_self,
                condition=_pending_return,
                active_areas=(AreaType.TRASH, AreaType.HAND, AreaType.DECK, AreaType.REMOVED, AreaType.FIELD, AreaType.BASE),
                official_effect=DESTROY_TEXT,
                official_timing="破壊時",
            ),
        ]
    )
    return card
