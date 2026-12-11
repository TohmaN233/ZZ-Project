from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_00_00_04_07"


def _self_placed_with_two_bs_mana(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.BASE
        and sum("BS" in mana.card.race_jp.split("|") for mana in source.owner.base) >= 2
    )


def _destroy_enemy_minion_or_force(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} placement requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion_or_force", 1, 1, source=source)
    if targets:
        engine.destroy_target(targets[0], source=source)


def _blesses_bs_cost_three_plus(_mana: CardInstance, target: CardInstance, _state: Any) -> bool:
    return (
        target.card.type in (CardType.F_MINION, CardType.B_MINION)
        and "BS" in target.card.race_jp.split("|")
        and sum(target.card.cost.values()) >= 3
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "加護：「BS」＋コスト3以上\n《ベース》\n【配置時】\n"
        "自分の種族「BS」を持つマナが2つ以上ある場合、相手のBP300以下のミニオンまたは"
        "相手のライフ4以上のフォース1つを破壊する。"
    )
    card.ability_en = (
        "Boost: BS + Cost 3 or Higher\n<Base> [When Placed]\n"
        "If you have at least two Mana belonging to the BS class, destroy one of your opponent's Minions "
        "with 300 BP or less, or one of your opponent's Forces with 4 or more Life."
    )
    card.race_jp = "ブレイヴ"
    if Keyword.KAGO not in card.keywords:
        card.keywords = [*card.keywords, Keyword.KAGO]
    card.bless_condition = _blesses_bs_cost_three_plus
    card.boost_bp = int(str(row.get("boost_bp") or "0").strip())
    card.boost_dp = int(str(row.get("boost_dp") or "0").strip())
    card.effects.append(EffectSpec(
        EffectTiming.ON_PLACE_BASE,
        _destroy_enemy_minion_or_force,
        condition=_self_placed_with_two_bs_mana,
        target_kind="enemy_minion_or_force",
        min_targets=1,
        max_targets=1,
        params={
            "max_bp": 300,
            "force_min_life": 4,
            "protection_operation": "destroy",
        },
        official_effect=(
            "自分の種族「BS」を持つマナが2つ以上ある場合、相手のBP300以下のミニオンまたは"
            "相手のライフ4以上のフォース1つを破壊する。"
        ),
        official_timing="配置時",
        active_areas=(AreaType.BASE,),
    ))
    return card
