from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_04_01_04_00"


def _evoker_blue_mana(source: CardInstance, state: Any) -> int:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    return sum(
        mana.area is AreaType.BASE
        and "エヴォーカー" in mana.card.race_jp.split("|")
        and engine._mana_color_of(mana) is Color.BLUE
        for mana in source.owner.base
    )


def _self_summoned_with_two_evokers(source: CardInstance, state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD and _evoker_blue_mana(source, state) >= 2


def _gain_movement_right(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.grant_movement_right(source.owner, 1)


def _own_blue_or_neutral_dp_damage(source: CardInstance, state: Any, ctx: Context) -> bool:
    damaged_by = ctx.source
    engine = state.engine
    return (
        source.area is AreaType.FIELD
        and state.active is source.owner
        and getattr(ctx, "damage_kind", None) == "minion_dp"
        and isinstance(damaged_by, CardInstance)
        and damaged_by is not source
        and damaged_by.owner is source.owner
        and damaged_by.area is AreaType.FIELD
        and damaged_by.card.type in (CardType.F_MINION, CardType.B_MINION)
        and engine is not None
        and engine._card_color(damaged_by.card) in (Color.BLUE, Color.COLORLESS)
    )


def _grant_dp_to_damage_source(_source: CardInstance, state: Any, ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.modify_stat(ctx.source, dp_delta=1, duration="permanent")


def _activate_mana(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "ally_base", 1, 1, source=source)
    if targets:
        engine.refresh_target(targets[0])


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend(
        [
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _gain_movement_right,
                condition=_self_summoned_with_two_evokers,
                official_effect="青のエヴォーカー・マナが2つ以上ある場合、移動権を1増やす。",
                official_timing="召喚時",
                active_areas=(AreaType.FIELD,),
            ),
            *(
                EffectSpec(
                    timing,
                    _activate_mana,
                    pre_target_fn=_grant_dp_to_damage_source,
                    condition=_own_blue_or_neutral_dp_damage,
                    target_kind="ally_base",
                    min_targets=1,
                    max_targets=1,
                    params={"only_rested": True},
                    official_effect="他の自分の青または無色のミニオンがDPによるダメージを与えるたび、そのミニオンにDP+1を付与し、自分のマナ1つをアクティブにする。",
                    official_timing="自分のターン",
                    active_areas=(AreaType.FIELD,),
                )
                for timing in (EffectTiming.ON_DAMAGE_PLAYER, EffectTiming.ON_DAMAGE_FORCE)
            ),
        ]
    )
    return card
