from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color, Keyword
from zz.model import CardInstance, Context, mana_color_of
from zz.pc01 import _card_from_row


CARD_ID = "purple_00_00_04_06"


def _self_placed_with_three_purple_mana(
    source: CardInstance,
    _state: Any,
    ctx: Context,
) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.BASE
        and sum(mana_color_of(mana) is Color.PURPLE for mana in source.owner.base) >= 3
    )


def _destroy_low_bp_enemy_and_draw(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} placement requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if not targets:
        return
    target = targets[0]
    engine.destroy_target(target, source=source)
    if target.area is AreaType.TRASH:
        engine.draw(source.owner, 1)


def _blesses_bs_cost_two_plus(_mana: CardInstance, target: CardInstance, _state: Any) -> bool:
    return (
        target.card.type in (CardType.F_MINION, CardType.B_MINION)
        and "BS" in target.card.race_jp.split("|")
        and sum(target.card.cost.values()) >= 2
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "加護：「BS」＋コスト2以上\n《ベース》\n【配置時】\n"
        "自分の紫マナが（このマナを含めて）3つ以上ある場合、"
        "相手のBP200以下のミニオン1体を破壊し、自分はカードを1枚引く。"
    )
    card.ability_en = (
        "Boost: BS + Cost 2 or Higher\n<Base> [When Placed]\n"
        "If you have three or more Purple Mana including this one, destroy one of your opponent's Minions "
        "with 200 BP or less, then draw one card."
    )
    card.race_jp = "ブレイヴ"
    if Keyword.KAGO not in card.keywords:
        card.keywords = [*card.keywords, Keyword.KAGO]
    card.bless_condition = _blesses_bs_cost_two_plus
    card.boost_bp = int(str(row.get("boost_bp") or "0").strip())
    card.boost_dp = int(str(row.get("boost_dp") or "0").strip())
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_PLACE_BASE,
        fn=_destroy_low_bp_enemy_and_draw,
        condition=_self_placed_with_three_purple_mana,
        target_kind="enemy_minion",
        min_targets=1,
        max_targets=1,
        params={"max_bp": 200, "protection_operation": "destroy"},
        official_effect=(
            "自分の紫マナが（このマナを含めて）3つ以上ある場合、"
            "相手のBP200以下のミニオン1体を破壊し、自分はカードを1枚引く。"
        ),
        official_timing="配置時",
        active_areas=(AreaType.BASE,),
    ))
    return card
