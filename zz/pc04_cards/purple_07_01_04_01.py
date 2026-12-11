from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_07_01_04_01"
CORE_ID = "colorless_00_00_04_03"
ABILITY_JP = (
    "コスト軽減：紫\n"
    "【召喚時】＆【破壊時】自分のトラッシュにある紫のミニオンカード1枚を手札に戻す。"
    "ただし、「魔羯邪神シュタイン・ボルグ」以外のカードを選ぶ。\n"
    "【自分のターン】自分の「コア」が加護しているミニオンがアタックするたび、"
    "相手のミニオン1体にBP-300を付与する。"
)
ABILITY_EN = (
    "Cost Reduction: Purple\n"
    "[When Summoned] & [When Destroyed] Return one Purple Minion card from your Trash "
    "to your hand, except a card named Stein-Bolg.\n"
    "[On Your Turn] Whenever a Minion you control with Core attacks, give one opposing "
    "Minion -300 BP."
)


def _purple_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or state.engine is None:
        return 0
    engine = state.engine
    return -engine.pc04_cost_reduction(source.owner, {Color.PURPLE})


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _self_destroyed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.target is source and source.area is AreaType.TRASH


def _return_purple_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(
        source.owner,
        "trash_minion",
        1,
        1,
        filter_fn=lambda target: (
            engine._card_color(target.card) is Color.PURPLE
            and target.card.name_jp != source.card.name_jp
        ),
        source=source,
    )
    if targets:
        engine.add_to_hand(source.owner, targets[0], from_area=AreaType.TRASH)


def _has_core(source: CardInstance) -> bool:
    return any(blessing.card.id == CORE_ID for blessing in source.blessings)


def _self_core_minion_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    attacker = ctx.source
    return bool(
        state.active is source.owner
        and attacker is not None
        and attacker.owner is source.owner
        and attacker.area is AreaType.FIELD
        and _has_core(attacker)
    )


def _weaken_enemy_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if targets:
        engine.modify_stat(targets[0], bp_delta=-300, duration="turn")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    card.ability_en = ABILITY_EN
    card.cost_aura = _purple_cost_reduction
    card.effects.extend(
        [
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _return_purple_minion,
                condition=_self_summoned,
                target_kind="trash_minion",
                min_targets=1,
                max_targets=1,
                params={
                    "card_types": (CardType.B_MINION, CardType.F_MINION),
                    "color": Color.PURPLE,
                    "exclude_card_id": CARD_ID,
                },
                official_effect=(
                    "自分のトラッシュにある紫のミニオンカード1枚を手札に戻す。"
                    "ただし、「魔羯邪神シュタイン・ボルグ」以外のカードを選ぶ。"
                ),
                official_timing="召喚時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_DESTROY,
                _return_purple_minion,
                condition=_self_destroyed,
                target_kind="trash_minion",
                min_targets=1,
                max_targets=1,
                params={
                    "card_types": (CardType.B_MINION, CardType.F_MINION),
                    "color": Color.PURPLE,
                    "exclude_card_id": CARD_ID,
                },
                official_effect=(
                    "自分のトラッシュにある紫のミニオンカード1枚を手札に戻す。"
                    "ただし、「魔羯邪神シュタイン・ボルグ」以外のカードを選ぶ。"
                ),
                official_timing="破壊時",
                active_areas=(AreaType.TRASH,),
            ),
            EffectSpec(
                EffectTiming.ON_ATTACK,
                _weaken_enemy_minion,
                condition=_self_core_minion_attacks,
                target_kind="enemy_minion",
                min_targets=1,
                max_targets=1,
                official_effect="相手のミニオン1体にBP-300を付与する。",
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
        ]
    )
    return card
