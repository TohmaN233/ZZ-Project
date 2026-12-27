from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex04_cards._shard2_local import engine_of, self_on_field
from zz.ex04_helpers import refresh_self_on_morph_spec, register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_05_01_EX04_00"


def _must_block(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not self_on_field(source, ctx):
        return
    engine.apply_status_flag(source, "battle:must_be_blocked", "debuff")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_damage_morph(
        card,
        colors=(Color.WHITE,),
        races=("仮面",),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」を持つ白のミニオンに変身できる。",
    )
    card.effects.append(
        refresh_self_on_morph_spec(
            official_effect="このミニオンをアクティブにする。",
            official_timing="変身時",
        )
    )
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_ATTACK,
            _must_block,
            condition=lambda source, _state, ctx: self_on_field(source, ctx),
            active_areas=(AreaType.FIELD,),
            official_effect="相手は必ずブロックする。",
            official_timing="アタック時",
        )
    )
    return card
