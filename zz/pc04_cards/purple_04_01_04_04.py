from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_04_01_04_04"
ABILITY_JP = (
    "【召喚時】\n"
    "お互いのデッキを上から1枚ずつ破棄する。\n"
    "【破壊時】\n"
    "自分の種族「エヴォーカー」を持つ紫マナがある場合、相手のコスト5以下のミニオン1体を破壊する。"
)


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _mill_both_decks(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    for player in state.players:
        engine.mill_deck(player, 1, source=source)


def _has_purple_evoker_mana(source: CardInstance, state: Any) -> bool:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    return any(
        mana.area is AreaType.BASE
        and mana.card.type is CardType.B_MINION
        and "エヴォーカー" in mana.card.race_jp.split("|")
        and engine._mana_color_of(mana) is Color.PURPLE
        for mana in source.owner.base
    )


def _self_destroyed_with_evoker_mana(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.target is source
        and source.area is AreaType.TRASH
        and _has_purple_evoker_mana(source, state)
    )


def _destroy_cheap_enemy(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if targets:
        engine.destroy_target(targets[0], source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    card.effects.extend(
        [
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _mill_both_decks,
                condition=_self_summoned,
                official_effect="お互いのデッキを上から1枚ずつ破棄する。",
                official_timing="召喚時",
            ),
            EffectSpec(
                EffectTiming.ON_DESTROY,
                _destroy_cheap_enemy,
                condition=_self_destroyed_with_evoker_mana,
                target_kind="enemy_minion",
                min_targets=1,
                max_targets=1,
                params={"max_cost": 5, "protection_operation": "destroy"},
                active_areas=(AreaType.TRASH,),
                official_effect="自分の種族「エヴォーカー」を持つ紫マナがある場合、相手のコスト5以下のミニオン1体を破壊する。",
                official_timing="破壊時",
            ),
        ]
    )
    return card
