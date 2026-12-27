from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming
from zz.enums import AreaType, Color
from zz.ex04_cards._shard2_local import host_won_battle
from zz.ex04_helpers import (
    bless_color_and_race,
    can_morph_now,
    configure_ex04_base_minion,
    make_morph_effect_spec,
)
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "white_00_00_EX04_01"
_EFFECT = "このミニオンがバトルに勝利するたび、種族「仮面」を持つ白のミニオンに変身できる。"


def _can_morph_on_win(source: CardInstance, state: Any, ctx) -> bool:
    if not host_won_battle(source, state, ctx):
        return False
    engine = getattr(state, "engine", None)
    host = ctx.source
    return bool(engine is not None and can_morph_now(engine, host, colors=(Color.WHITE,), races=("仮面",)))


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    configure_ex04_base_minion(card, row, bless_condition=bless_color_and_race(Color.WHITE))
    card.effects.append(
        make_morph_effect_spec(
            timing=EffectTiming.ON_BATTLE_WIN,
            condition=_can_morph_on_win,
            colors=(Color.WHITE,),
            races=("仮面",),
            optional=True,
            official_effect=_EFFECT,
            official_timing="常時",
            active_areas=(AreaType.BLESSING,),
            granted_by_blessing=True,
        )
    )
    return card
