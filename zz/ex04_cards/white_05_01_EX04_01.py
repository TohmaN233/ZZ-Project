from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import opponent_of
from zz.ex04_cards._shard2_local import engine_of, self_on_field
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_05_01_EX04_01"
_LOCK = "次の相手のターン終了時まで、相手のプレイヤーに「自分のミニオン全てと自分のマナ全ては移動できない。」を与える。"


def _lock_movement(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not self_on_field(source, ctx):
        return
    engine.lock_next_opponent_turn_movement(opponent_of(state, source.owner))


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
    for timing, label in ((EffectTiming.ON_SUMMON, "召喚時"), (EffectTiming.ON_MORPH, "変身時")):
        card.effects.append(
            EffectSpec(
                timing,
                _lock_movement,
                condition=lambda source, _state, ctx: self_on_field(source, ctx),
                active_areas=(AreaType.FIELD,),
                official_effect=_LOCK,
                official_timing=label,
            )
        )
    return card
