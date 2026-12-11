from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import has_any_blessing, is_on_field, register_cost_reduction, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_10_01_EX03_00"


def _blessed_self_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    return ctx.source is source and state.active is source.owner and has_any_blessing(source)


def _summon_other_purple(source: CardInstance, state: Any, _ctx: Context) -> None:
    if not has_any_blessing(source):
        return
    engine = require_engine(state, CARD_ID)
    targets = engine.select_target(source.owner, "trash_field_minion", 1, 1, source=source)
    if not targets or targets[0] not in source.owner.trash:
        return
    engine.summon_from_trash(source.owner, targets[0])


def _self_blessed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    blessing = ctx.target
    return (
        ctx.source is source
        and isinstance(blessing, CardInstance)
        and blessing in source.blessings
    )


def _grant_bp_minus_500(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if not targets:
        return
    engine.modify_stat(targets[0], bp_delta=-500, duration="permanent")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_cost_reduction(card, {Color.PURPLE})
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _summon_other_purple,
                condition=_blessed_self_attacks,
                target_kind="trash_field_minion",
                min_targets=1,
                max_targets=1,
                params={
                    "color": Color.PURPLE,
                    "exclude_card_id": CARD_ID,
                    "puts_targets_on_field": True,
                },
                official_effect="このミニオンに［加護］が付与されている場合、自分のトラッシュにある、「騎士の覇王ソーディアス・アーサー」以外の紫のフィールド・ミニオンカード1枚を出す。",
                official_timing="アタック時",
                official_condition="このミニオンに［加護］が付与されている場合",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_BLESS,
                _grant_bp_minus_500,
                condition=_self_blessed,
                target_kind="enemy_minion",
                min_targets=1,
                max_targets=1,
                official_effect="相手のミニオン1体にBP-500を付与する。",
                official_timing="加護時",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
