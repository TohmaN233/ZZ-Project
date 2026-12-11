from __future__ import annotations

from typing import Any

from zz.effects import EffectTiming, build_effect
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "white_01_01_04_01"


def _opponent_turn_red_white_aura(
    source: CardInstance,
    target: CardInstance,
    state: Any,
) -> tuple[int, int]:
    if (
        source.area is AreaType.FIELD
        and state.active is not source.owner
        and target.area is AreaType.FIELD
        and target.owner is source.owner
        and target is not source
        and target.card.type is CardType.F_MINION
        and target.card.printed_color in (Color.RED, Color.WHITE)
    ):
        return 100, 0
    return 0, 0


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【相手のターン】\n他の自分の赤または白のミニオン全てをBP+100する。\n"
        "【常時】\nこのミニオンはベースに移動するとき、レスト状態で移動する。"
    )
    card.aura = _opponent_turn_red_white_aura
    card.effects.append(build_effect(
        "move_to_base_rested",
        EffectTiming.MOVE_TO_BASE,
        official_effect="このミニオンはベースに移動するとき、レスト状態で移動する。",
        official_timing="常時",
        active_areas=(AreaType.BASE,),
    ))
    return card
