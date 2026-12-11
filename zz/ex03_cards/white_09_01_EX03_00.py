from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import BS_RACE, base_mana_color_count, has_race, is_on_field, place_cores_to_base, register_cost_reduction, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_09_01_EX03_00"
_ACTIVATE_MAX_COST = 8


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _rest_target_kind(source: CardInstance, state: Any, _ctx: Context) -> str | None:
    if base_mana_color_count(source.owner, state, Color.GREEN) >= 2:
        return "enemy_minion"
    return None


def _rest_enemies_and_place_cores(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    if base_mana_color_count(source.owner, state, Color.GREEN) >= 2:
        targets = engine.select_target(source.owner, "enemy_minion", 5, 5, source=source)
        for target in targets:
            if target.area is AreaType.FIELD and target in target.owner.field:
                engine.rest_target(target)
    if base_mana_color_count(source.owner, state, Color.WHITE) >= 2:
        place_cores_to_base(source, state, 3, rested=True)


def _self_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    return ctx.source is source and state.active is source.owner


def _self_blocks(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _activate_cheap_bs(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)

    def legal(target: CardInstance) -> bool:
        return has_race(target.card, BS_RACE) and sum(target.card.cost.values()) <= _ACTIVATE_MAX_COST

    targets = engine.select_target(
        source.owner,
        "ally_minion",
        1,
        1,
        filter_fn=legal,
        source=source,
    )
    if not targets:
        return
    engine.refresh_target(targets[0])


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_cost_reduction(card, {Color.WHITE, Color.GREEN})
    activate = dict(
        target_kind="ally_minion",
        min_targets=1,
        max_targets=1,
        params={"race": BS_RACE, "max_cost": _ACTIVATE_MAX_COST},
        official_effect="自分の種族「BS」を持つコスト8以下のミニオン1体をアクティブにする。",
        active_areas=(AreaType.FIELD,),
    )
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _rest_enemies_and_place_cores,
                condition=_self_summoned,
                target_kind_resolver=_rest_target_kind,
                min_targets=5,
                max_targets=5,
                params={
                    "place_outside_base_amount": 3,
                    "place_outside_base_min_white_mana": 2,
                    "protection_operation": "rest",
                },
                official_effect="自分の緑マナが2つ以上ある場合、相手のミニオン5体をレストさせる。自分の白マナが2つ以上ある場合、自分は「コア」3つをレスト状態でベースに置く。",
                official_timing="召喚時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _activate_cheap_bs,
                condition=_self_attacks,
                official_timing="アタック時",
                **activate,
            ),
            EffectSpec(
                EffectTiming.ON_BLOCK,
                _activate_cheap_bs,
                condition=_self_blocks,
                official_timing="ブロック時",
                **activate,
            ),
        )
    )
    return card
