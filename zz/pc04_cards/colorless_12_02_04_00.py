from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_12_02_04_00"
ALEX_ID = "colorless_04_02_04_01"
REDUCTION_COLORS = frozenset({Color.RED, Color.YELLOW, Color.WHITE, Color.GREEN, Color.BLUE, Color.PURPLE})
QUALIFYING_RACES = frozenset({"ドラゴン", "光導"})


def nova_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or target.area is not AreaType.HAND or source.owner is not target.owner:
        return 0
    engine = state.engine
    if engine is None:
        return 0
    return -engine.pc04_cost_reduction(source.owner, REDUCTION_COLORS)


def _own_attack_player(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and state.active is source.owner
        and ctx.target in state.players
        and ctx.target is not source.owner
    )


def _heal_and_damage_per_dragon_or_zodiac(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    count = sum(
        minion.area is AreaType.FIELD
        and minion.card.type in (CardType.F_MINION, CardType.B_MINION)
        and any(race in QUALIFYING_RACES for race in minion.card.race_jp.split("|"))
        for minion in source.owner.field
    )
    opponent = state.players[1 - state.players.index(source.owner)]
    for _ in range(count):
        engine.heal(source.owner, 1)
        engine._damage_player(opponent, 1, source=source, damage_kind="minion_dp")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "［飛来］\nコスト軽減：赤黄白緑青紫\n【アタック時】\n"
        "このミニオンがプレイヤーにアタックした場合、自分の種族「ドラゴン」または「光導」を持つミニオン1体毎に、"
        "自分のプレイヤーを1回復し、相手のプレイヤーに1ダメージを与える。"
    )
    card.ability_en = (
        "Swoop\nCost Reduction: Red, Yellow, White, Green, Blue, Purple\n[When Attacking] If this Minion attacks a Player, "
        "for each of your Minions belonging to the Dragon or Zodiac Deity class, restore 1 Life to your Player and deal 1 damage to your opponent's Player."
    )
    card.race_jp = "BS|光導|ドラゴン"
    if Keyword.FLYING not in card.keywords:
        card.keywords = list(card.keywords) + [Keyword.FLYING]
    card.cost_aura = nova_cost_reduction
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_ATTACK,
        fn=_heal_and_damage_per_dragon_or_zodiac,
        condition=_own_attack_player,
        official_effect=(
            "自分の種族「ドラゴン」または「光導」を持つミニオン1体毎に、自分のプレイヤーを1回復し、相手のプレイヤーに1ダメージを与える。"
        ),
        official_timing="アタック時",
    ))
    return card
