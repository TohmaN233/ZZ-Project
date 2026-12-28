from __future__ import annotations

from typing import Any

from zz.cards import CARD_REGISTRY
from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex04_helpers import ex04_print_id
from zz.pc01 import _card_from_row


CARD_ID = "red_06_01_EX04_00"
TOKEN_ID = "red_01_03_EX04_00"
OFFICIAL = "「屑ヤミー」1体を出す。"


def _self_on_field(source, _state, ctx) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD and source in source.owner.field


def _self_attack(source, state, ctx) -> bool:
    return _self_on_field(source, state, ctx) and state.active is source.owner


def _spawn_scrap(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    token = CARD_REGISTRY.get(ex04_print_id(source, TOKEN_ID))
    if token is None:
        return
    engine.create_tokens(source.owner, [token], source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _spawn_scrap,
            condition=_self_on_field,
            template_id="create_tokens",
            params={"self_event_only": True, "amount": 1, "announcement_group": "ex04_uva_scrap"},
            official_effect=OFFICIAL,
            official_timing="召喚時",
        )
    )
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_ATTACK,
            _spawn_scrap,
            condition=_self_attack,
            template_id="create_tokens",
            params={"self_event_only": True, "amount": 1, "announcement_group": "ex04_uva_scrap"},
            official_effect=OFFICIAL,
            official_timing="アタック時",
        )
    )
    return card
