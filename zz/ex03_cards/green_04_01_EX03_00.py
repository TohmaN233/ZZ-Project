from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex03_helpers import BRAVE_RACE, has_any_blessing, has_race, is_on_field, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_04_01_EX03_00"
_MOVE_KEY = "green_04_01_EX03_00_move_right"


def _own_turn(source: CardInstance, state: Any, _ctx: Context) -> bool:
    return is_on_field(source) and state.active is source.owner


def _brave_bless_on_own_turn(source: CardInstance, state: Any, ctx: Context) -> bool:
    mana = ctx.target
    return (
        _own_turn(source, state, ctx)
        and ctx.controller is source.owner
        and isinstance(mana, CardInstance)
        and has_race(mana.card, BRAVE_RACE)
    )


def _grant_move_right(source: CardInstance, state: Any, _ctx: Context) -> None:
    if not is_on_field(source):
        return
    require_engine(state, CARD_ID).grant_movement_right(source.owner, 1)


def _self_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    return ctx.source is source and state.active is source.owner


def _rest_per_blessed_ally(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    count = sum(1 for minion in source.owner.field if has_any_blessing(minion))
    if count <= 0:
        return
    targets = engine.select_target(source.owner, "enemy_minion", count, count, source=source)
    for target in targets:
        engine.rest_target(target)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.CONTINUOUS,
                lambda _source, _state, _ctx: None,
                condition=_own_turn,
                params={"allow_rested_bless": True, "allow_rested_bless_race": BRAVE_RACE},
                official_effect="自分の種族「ブレイヴ」と[加護]を持つマナ全ては、レスト状態でも付与することができる。",
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_BLESS,
                _grant_move_right,
                condition=_brave_bless_on_own_turn,
                params={"non_stacking_key": _MOVE_KEY},
                official_effect="自分の種族「ブレイヴ」を持つ[加護]を付与するたび、自分の移動権を1増やす。この効果は重複しない。",
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _rest_per_blessed_ally,
                condition=_self_attacks,
                target_kind="enemy_minion",
                min_targets=1,
                max_targets=1,
                params={
                    "exact_target_count_from_own_blessed_minions": True,
                    "protection_operation": "rest",
                },
                official_effect="自分の[加護]が付与されているミニオン1体毎に、相手のミニオン1体をレストする。",
                official_timing="アタック時",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
