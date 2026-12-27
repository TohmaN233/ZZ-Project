from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.ex03_helpers import has_race
from zz.ex04_helpers import bless_color_and_race, blessing_host, configure_ex04_base_minion
from zz.model import CardInstance, Context, card_color
from zz.pc01 import _card_from_row


CARD_ID = "white_00_00_EX04_00"
_EFFECT = "このミニオンは、相手のマジックの効果で選択できない。"


def _attached_white_mask(source: CardInstance, _state: Any, ctx: Context) -> bool:
    host = blessing_host(source)
    if host is None or host.card.type is not CardType.F_MINION:
        return False
    if card_color(host.card) is not Color.WHITE or not has_race(host, "仮面"):
        return False
    target = getattr(ctx, "target", None)
    return target is None or target is host


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    configure_ex04_base_minion(card, row, bless_condition=bless_color_and_race(Color.WHITE))
    card.effects.append(
        EffectSpec(
            EffectTiming.CONTINUOUS,
            lambda _s, _st, _ctx: None,
            condition=_attached_white_mask,
            active_areas=(AreaType.BLESSING,),
            params={
                "granted_by_blessing": True,
                "protect_from_opponent_magic_select": True,
            },
            official_effect=_EFFECT,
            official_timing="常時",
            official_condition="付与能力",
        )
    )
    return card
