from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import has_race, is_on_field, opponent_of
from zz.ex04_cards._shard2_local import engine_of
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_04_01_EX04_00"
_WIN = "自分の種族「仮面」を持つミニオンがバトルに勝利するたび、相手のプレイヤーに1ダメージを与える。"


def _own_mask_won(source: CardInstance, state: Any, ctx: Context) -> bool:
    winner = ctx.source
    return (
        is_on_field(source)
        and isinstance(winner, CardInstance)
        and winner.owner is source.owner
        and has_race(winner, "仮面")
        and state.active is source.owner
    )


def _damage_player(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    winner = ctx.source
    if engine is None or not is_on_field(source) or not isinstance(winner, CardInstance):
        return
    engine._damage_player(opponent_of(state, source.owner), 1, source=source)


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
        EffectSpec(
            EffectTiming.ON_BATTLE_WIN,
            _damage_player,
            condition=_own_mask_won,
            active_areas=(AreaType.FIELD,),
            official_effect=_WIN,
            official_timing="自分のターン",
        )
    )
    return card
