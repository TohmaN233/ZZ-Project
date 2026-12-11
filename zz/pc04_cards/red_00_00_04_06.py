from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_00_00_04_06"
ATTACK_EFFECT = "自分はカードを1枚引き、相手のBP300以下のミニオン1体を破壊する。"


def _host_is_attacking(source: CardInstance, _state: Any, ctx: Context) -> bool:
    host = ctx.source
    return (
        isinstance(host, CardInstance)
        and host.owner is source.owner
        and host.area is AreaType.FIELD
        and host in source.owner.field
        and source.area is AreaType.BLESSING
        and source in host.blessings
    )


def _draw_one(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} Bless effect requires an Engine")
    engine.draw(source.owner, 1)


def _destroy_low_bp_enemy(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} Bless effect requires an Engine")
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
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
        "加護：「BS」＋コスト3以上\n《付与能力》\n【アタック時】\n"
        + ATTACK_EFFECT
    )
    card.ability_en = (
        "Boost: BS + Cost 3 or Higher\n<Granted Ability> [When Attacking]\n"
        "Draw one card, then destroy one of your opponent's Minions with 300 BP or less."
    )
    card.race_jp = "ブレイヴ"
    if Keyword.KAGO not in card.keywords:
        card.keywords = [*card.keywords, Keyword.KAGO]
    card.bless_condition = _blesses_bs_cost_three_plus
    card.boost_bp = int(str(row.get("boost_bp") or "0").strip())
    card.boost_dp = int(str(row.get("boost_dp") or "0").strip())
    card.effects.append(EffectSpec(
        EffectTiming.ON_ATTACK,
        _destroy_low_bp_enemy,
        condition=_host_is_attacking,
        target_kind="enemy_minion",
        pre_target_fn=_draw_one,
        params={"max_bp": 300, "protection_operation": "destroy", "granted_by_blessing": True},
        official_effect=ATTACK_EFFECT,
        official_timing="アタック時",
        active_areas=(AreaType.BLESSING,),
    ))
    return card
