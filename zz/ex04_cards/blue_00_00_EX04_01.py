from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex04_helpers import bless_race, configure_ex04_base_minion
from zz.pc01 import _card_from_row


CARD_ID = "blue_00_00_EX04_01"
OFFICIAL = "このミニオンがフォースにアタックしている場合、このミニオンはブロックされない。"


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    configure_ex04_base_minion(card, row, bless_condition=bless_race("仮面"))
    card.effects.append(
        EffectSpec(
            EffectTiming.CONTINUOUS,
            lambda _source, _state, _ctx: None,
            active_areas=(AreaType.BLESSING,),
            params={
                "granted_by_blessing": True,
                "unblockable_when_attacking_force": True,
            },
            official_effect=OFFICIAL,
            official_timing="自分のターン",
            official_condition="付与能力",
        )
    )
    return card
