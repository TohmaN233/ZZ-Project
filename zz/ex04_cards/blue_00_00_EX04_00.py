from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex04_helpers import bless_color_and_race, blessing_host, can_morph_now, configure_ex04_base_minion
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_00_00_EX04_00"
OFFICIAL = "自分の移動権を1消費する。消費した場合、種族「仮面」を持つ青のミニオンに変身する。"
COLORS = (Color.BLUE,)
RACES = ("仮面",)


def _can_pay(source: CardInstance, state: Any, ctx: Context) -> bool:
    host = blessing_host(source)
    return (
        host is not None
        and ctx.source is host
        and state.active is host.owner
        and host.owner.movement_right_count >= 1
    )


def _morph_kind(source: CardInstance, state: Any, _ctx: Context) -> str | None:
    engine = getattr(state, "engine", None)
    host = blessing_host(source)
    if engine is None or host is None:
        return None
    if can_morph_now(engine, host, colors=COLORS, races=RACES):
        return "deck_field_minion"
    return None


def _pay_then_morph(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    host = blessing_host(source)
    if engine is None or host is None or host not in host.owner.field:
        return
    if host.owner.movement_right_count < 1:
        return
    host.owner.movement_right_count -= 1
    engine.morph_from_deck(host, colors=COLORS, races=RACES, optional=False)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    configure_ex04_base_minion(card, row, bless_condition=bless_color_and_race(Color.BLUE, "仮面"))
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_ATTACK,
            _pay_then_morph,
            condition=_can_pay,
            target_kind="deck_field_minion",
            target_kind_resolver=_morph_kind,
            min_targets=1,
            max_targets=1,
            active_areas=(AreaType.BLESSING,),
            params={
                "granted_by_blessing": True,
                "colors_any": COLORS,
                "races_all": RACES,
                "max_cost_from_owner_base_count": True,
                "morph_from_deck": True,
            },
            official_effect=OFFICIAL,
            official_timing="アタック時",
            official_condition="付与能力",
        )
    )
    return card
