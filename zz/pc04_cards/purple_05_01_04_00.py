from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context, ForceInstance
from zz.pc01 import _card_from_row


CARD_ID = "purple_05_01_04_00"
ABILITY_JP = (
    "【召喚時】\n"
    "自分の種族「エヴォーカー」を持つ紫マナが2つ以上ある場合、相手のフォース1つに1ダメージを与える。\n"
    "【自分のターン】\n"
    "自分の紫または無色のミニオンが与えるダメージでフォースが破壊されるたび、"
    "自分の紫マナ1つをベースに置き、自分はカードを1枚引く。この効果は重複しない。"
)
ABILITY_EN = (
    "[When Summoned]\n"
    "If you have two or more Purple Mana belonging to the Evoker race in your Base, "
    "deal 1 damage to one of your opponent's Forces.\n"
    "[On Your Turn]\n"
    "Whenever damage from one of your Purple or Colorless Minions destroys a Force, "
    "place one Purple Mana into your Base and draw one card. This effect cannot stack."
)


def _has_purple_evoker_mana(source: CardInstance, state: Any) -> bool:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    return sum(
        1
        for mana in source.owner.base
        if mana.area is AreaType.BASE
        and mana.card.type is CardType.B_MINION
        and "エヴォーカー" in mana.card.race_jp.split("|")
        and engine._mana_color_of(mana) is Color.PURPLE
    ) >= 2


def _self_summoned_with_evoker_mana(source: CardInstance, state: Any, ctx: Context) -> bool:
    return ctx.source is source and _has_purple_evoker_mana(source, state)


def _damage_enemy_force(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "enemy_force", 1, 1, source=source)
    if targets:
        engine._damage_force(targets[0], 1, source)


def _qualifying_force_destroyed(source: CardInstance, state: Any, ctx: Context) -> bool:
    engine = state.engine
    damage_source = ctx.source
    force = ctx.target
    if (
        engine is None
        or source.area is not AreaType.FIELD
        or state.active is not source.owner
        or not isinstance(force, ForceInstance)
        or not force.destroyed
        or not isinstance(damage_source, CardInstance)
        or damage_source.owner is not source.owner
        or damage_source.card.type not in (CardType.F_MINION, CardType.B_MINION)
        or engine._card_color(damage_source.card) not in (Color.PURPLE, Color.COLORLESS)
    ):
        return False
    same_effect_sources = [
        candidate
        for candidate in source.owner.field
        if candidate.area is AreaType.FIELD and candidate.card.id == CARD_ID
    ]
    return bool(same_effect_sources) and source is min(same_effect_sources, key=lambda item: item.iid)


def _place_mana_effect() -> EffectSpec:
    return build_effect(
        "place_colorless_mana",
        EffectTiming.ON_DAMAGE_FORCE,
        condition=_qualifying_force_destroyed,
        mana_color=Color.PURPLE,
        announcement_group="force_destroyed",
        official_effect="自分の紫マナ1つをベースに置く。",
        official_timing="自分のターン",
    )


def _draw_after_placing_mana_effect() -> EffectSpec:
    return build_effect(
        "draw_cards",
        EffectTiming.ON_DAMAGE_FORCE,
        condition=_qualifying_force_destroyed,
        amount=1,
        announcement_group="force_destroyed",
        official_effect="自分はカードを1枚引く。",
        official_timing="自分のターン",
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    card.ability_en = ABILITY_EN
    card.effects.extend(
        [
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _damage_enemy_force,
                condition=_self_summoned_with_evoker_mana,
                target_kind="enemy_force",
                min_targets=1,
                max_targets=1,
                official_effect="自分の種族「エヴォーカー」を持つ紫マナが2つ以上ある場合、相手のフォース1つに1ダメージを与える。",
                official_timing="召喚時",
            ),
            _place_mana_effect(),
            _draw_after_placing_mana_effect(),
        ]
    )
    return card
