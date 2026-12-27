from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.ex03_helpers import opponent_of
from zz.ex04_cards._shard2_local import engine_of, self_on_field, total_cost
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_03_01_EX04_00"
_BANISH = "相手のトラッシュにある、コスト5以下のフィールド・ミニオンカード全てを除外する。"


def _banish_trash(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not self_on_field(source, ctx):
        return
    opponent = opponent_of(state, source.owner)
    for ci in list(opponent.trash):
        if ci.area is not AreaType.TRASH or ci not in opponent.trash:
            continue
        if ci.card.type is not CardType.F_MINION or ci.card.is_token or total_cost(ci.card) > 5:
            continue
        opponent.trash.remove(ci)
        engine._reset_card_zone_state(ci)
        ci.area = AreaType.REMOVED
        opponent.removed.append(ci)
        engine._record_zone_move(ci, AreaType.TRASH, AreaType.REMOVED, cause="banish")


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
    for timing in (EffectTiming.ON_SUMMON, EffectTiming.ON_MORPH):
        card.effects.append(
            EffectSpec(
                timing,
                _banish_trash,
                condition=lambda source, _state, ctx: self_on_field(source, ctx),
                active_areas=(AreaType.FIELD,),
                official_effect=_BANISH,
                official_timing="召喚時" if timing is EffectTiming.ON_SUMMON else "変身時",
            )
        )
    return card
