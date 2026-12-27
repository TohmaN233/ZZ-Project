from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import is_on_field, opponent_of
from zz.ex04_cards._shard2_local import engine_of, own_turn_opponent_targetable, self_on_field, total_cost
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_07_01_EX04_00"
_BANISH = "相手のコスト3以下のミニオン全てを除外する。その後、このミニオンをアクティブにする。"


def _banish_then_refresh(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not self_on_field(source, ctx):
        return
    opponent = opponent_of(state, source.owner)
    for target in list(opponent.field):
        if not is_on_field(target) or total_cost(target.card) > 3:
            continue
        engine.banish_target(target, source=source, effect_controller=source.owner)
    if is_on_field(source):
        engine.refresh_target(source)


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
                _banish_then_refresh,
                condition=lambda source, _state, ctx: self_on_field(source, ctx),
                active_areas=(AreaType.FIELD,),
                official_effect=_BANISH,
                official_timing=label,
            )
        )
    card.effect_targetable = own_turn_opponent_targetable
    return card
