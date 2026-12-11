from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_11_01_04_00"


def _red_free_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or target.area is not AreaType.HAND or source.owner is not target.owner:
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} cost reduction requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.RED})


def _self_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD and state.active is source.owner


def _weaken_other_minion_and_refresh(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} attack effect requires an Engine")
    targets = engine.select_target(
        source.owner,
        "ally_minion",
        0,
        1,
        filter_fn=lambda target: target is not source and target.card.id != CARD_ID,
        source=source,
    )
    if not targets:
        return
    engine.modify_stat(targets[0], bp_delta=-300, duration="turn")
    engine.modify_stat(source, bp_delta=300, duration="turn")
    engine.refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "BS|ドラゴン"
    card.ability_jp = (
        "コスト軽減：赤\n"
        "【アタック時】\n"
        "他の自分の「幻羅星龍ガイ・アスラ」以外のミニオン1体にBP-300を付与することができる。"
        "そうした場合、このミニオンにBP+300を付与し、アクティブにする。"
    )
    card.cost_aura = _red_free_cost_reduction
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_ATTACK,
        fn=_weaken_other_minion_and_refresh,
        condition=_self_attacks,
        target_kind="ally_minion",
        min_targets=0,
        max_targets=1,
        optional=True,
        params={"exclude_source": True, "exclude_card_id": CARD_ID},
        official_effect=(
            "他の自分の「幻羅星龍ガイ・アスラ」以外のミニオン1体にBP-300を付与することができる。"
            "そうした場合、このミニオンにBP+300を付与し、アクティブにする。"
        ),
        official_timing="アタック時",
        active_areas=(AreaType.FIELD,),
    ))
    return card
