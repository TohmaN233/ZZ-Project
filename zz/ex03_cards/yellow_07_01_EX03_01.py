from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import register_cost_reduction, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_07_01_EX03_01"
_BP_DELTA = -400
_TRASH_COLORS = (Color.YELLOW, Color.COLORLESS)


def _returned_from_trash(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.target is source and source.area is AreaType.TRASH


def _replacement_marker(source: CardInstance, state: Any, _ctx: Context) -> None:
    if getattr(state, "engine", None) is None or source.area is not AreaType.TRASH:
        return


def _self_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    return ctx.source is source and state.active is source.owner


def _exile_trash_card(engine: Any, card: CardInstance) -> bool:
    owner = card.owner
    if card not in owner.trash or card.area is not AreaType.TRASH:
        return False
    owner.trash.remove(card)
    card.area = AreaType.REMOVED
    owner.removed.append(card)
    engine._record_zone_move(card, AreaType.TRASH, AreaType.REMOVED)
    return True


def _banish_then_reduce_bp(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    chosen = engine.select_target(source.owner, "trash_card", 0, 1, source=source)
    if not chosen or not _exile_trash_card(engine, chosen[0]):
        return
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if not targets or targets[0].area is not AreaType.FIELD or targets[0] not in targets[0].owner.field:
        return
    engine.modify_stat(targets[0], bp_delta=_BP_DELTA, duration="permanent")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_cost_reduction(card, {Color.YELLOW, Color.PURPLE})
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_RETURN_TO_HAND,
                _replacement_marker,
                condition=_returned_from_trash,
                params={"return_from_trash_enters_field": True},
                official_effect="自分のトラッシュからこのカードを手札に戻す場合、このミニオンを出す。",
                official_timing="トラッシュ",
                active_areas=(AreaType.TRASH,),
            ),
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _banish_then_reduce_bp,
                condition=_self_attacks,
                target_kind="trash_card",
                min_targets=0,
                max_targets=1,
                optional=True,
                params={
                    "colors_any": list(_TRASH_COLORS),
                    "followup_target_kind": "enemy_minion",
                },
                official_effect="自分のトラッシュにある黄または無色のカード1枚を除外できる。そうした場合、相手のミニオン1体にBP-400を付与する。",
                official_timing="アタック時",
                active_areas=(AreaType.FIELD,),
            ),
        )
    )
    return card
