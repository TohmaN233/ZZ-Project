from __future__ import annotations

from typing import Any

from zz.cards import CARD_REGISTRY
from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex04_helpers import ex04_print_id
from zz.pc01 import _card_from_row


CARD_ID = "yellow_06_01_EX04_00"
TOKEN_ID = "yellow_02_03_EX04_00"
SUMMON_TEXT = "「トリロバイトマギア」2体を出す。"
END_TEXT = "自分のミニオン・トークン全てにBP+100を付与する。"


def _self_summoned(source, _state, ctx) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD and source in source.owner.field


def _own_turn_end(source, state, _ctx) -> bool:
    return state.active is source.owner and source.area is AreaType.FIELD and source in source.owner.field


def _spawn_pair(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    token = CARD_REGISTRY.get(ex04_print_id(source, TOKEN_ID))
    if token is None:
        return
    engine.create_tokens(source.owner, [token, token], source=source)


def _buff_tokens(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    for minion in list(source.owner.field):
        if minion.area is AreaType.FIELD and minion.card.is_token:
            engine.modify_stat(minion, bp_delta=100, duration="permanent")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend(
        [
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _spawn_pair,
                condition=_self_summoned,
                template_id="create_tokens",
                params={"self_event_only": True, "amount": 2},
                official_effect=SUMMON_TEXT,
                official_timing="召喚時",
            ),
            EffectSpec(
                EffectTiming.TURN_END,
                _buff_tokens,
                condition=_own_turn_end,
                official_effect=END_TEXT,
                official_timing="自分のターン終了時",
            ),
        ]
    )
    return card
