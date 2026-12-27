from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.ex03_helpers import is_on_field
from zz.ex04_helpers import register_trash_return_on_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_02_02_EX04_00"
_CAST = "このターン中、自分のミニオン1体をBP+200する。相手のターンである場合、さらに、そのミニオンをアクティブにする。"
_TRASH = "自分のミニオンが変身するたび、このカードを手札に戻す。この効果は重複しない。"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _boost(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None:
        return
    targets = engine.select_target(
        source.owner,
        "ally_minion",
        1,
        1,
        filter_fn=lambda target: is_on_field(target) and target.card.type is CardType.F_MINION,
        source=source,
    )
    if not targets:
        return
    target = targets[0]
    if not is_on_field(target) or target.owner is not source.owner:
        return
    engine.modify_stat(target, bp_delta=200, duration="turn")
    if state.active is not source.owner:
        engine.refresh_target(target)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _boost,
            condition=_self_cast,
            target_kind="ally_minion",
            min_targets=1,
            max_targets=1,
            official_effect=_CAST,
            official_timing="メイン",
            active_areas=(AreaType.RESOLVING,),
        )
    )
    register_trash_return_on_morph(card, official_effect=_TRASH)
    return card
