from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import is_on_field
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_06_01_EX04_00"


def _self_on_field(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and is_on_field(source)


def _movement_then_ready(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    source.owner.movement_right_count += 1
    engine.refresh_target(source)


def _debuff(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    for target in targets:
        already_lost = max(0, -target.permanent_dp_mod)
        remaining_printed = max(0, target.card.dp - already_lost)
        engine.modify_stat(
            target,
            bp_delta=-300,
            dp_delta=-min(1, remaining_printed),
            duration="permanent",
        )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_damage_morph(
        card,
        colors=(Color.BLUE,),
        races=("仮面",),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」を持つ青のミニオンに変身できる。",
    )
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_MORPH,
            _movement_then_ready,
            condition=_self_on_field,
            active_areas=(AreaType.FIELD,),
            official_effect="自分の移動権を1増やす。その後、このミニオンをアクティブにする。",
            official_timing="変身時",
        )
    )
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_ATTACK,
            _debuff,
            condition=_self_on_field,
            target_kind="enemy_minion",
            active_areas=(AreaType.FIELD,),
            params={"self_event_only": True, "protection_operation": "debuff"},
            official_effect="相手のミニオン1体にBP-300と本来の数値にDP-1を付与する。",
            official_timing="アタック時",
        )
    )
    return card
