from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Keyword
from zz.ex03_helpers import is_on_field, opponent_of
from zz.ex04_cards._shard2_local import add_keyword_if_missing, engine_of, self_on_field
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_04_01_EX04_01"
_DEBUFF = "このターン中、相手のミニオン全てをBP-100する。"


def _debuff(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not self_on_field(source, ctx):
        return
    for target in list(opponent_of(state, source.owner).field):
        if is_on_field(target):
            engine.modify_stat(target, bp_delta=-100, duration="turn")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    add_keyword_if_missing(card, Keyword.FLYING)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _debuff,
            condition=lambda source, _state, ctx: self_on_field(source, ctx),
            active_areas=(AreaType.FIELD,),
            official_effect=_DEBUFF,
            official_timing="召喚時",
        )
    )
    return card
