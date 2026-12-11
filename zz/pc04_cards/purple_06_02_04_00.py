from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_06_02_04_00"
ABILITY_JP = (
    "このカードは種族「アルカナ」を持つ。\n"
    "【メイン】\n"
    "自分のトラッシュにある紫または無色のフィールド・ミニオンカード1枚を出す。"
    "そのミニオンに相手の破壊されたフォース1つ毎に、BP+200を付与する。"
    "その後、このカードを除外する。"
)
ABILITY_EN = (
    "This card has the Race \"Arcana\".\n"
    "[Main]\n"
    "Put one Purple or Colorless Field Minion card from your Trash onto the Field. "
    "That Minion gets +200 BP for each of your opponent's destroyed Forces. "
    "Then banish this card."
)


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _summon_and_boost(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "ally_trash_minion", 1, 1, source=source)
    if not targets:
        return

    minion = targets[0]
    engine.summon_from_trash(source.owner, minion, rested=False)
    if minion.area is not AreaType.FIELD:
        return
    opponent = state.players[1 - state.players.index(source.owner)]
    destroyed_forces = sum(1 for force in opponent.forces if force.destroyed)
    if destroyed_forces:
        engine.modify_stat(minion, bp_delta=200 * destroyed_forces, duration="permanent")
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    card.ability_en = ABILITY_EN
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _summon_and_boost,
            condition=_self_cast,
            target_kind="ally_trash_minion",
            min_targets=1,
            max_targets=1,
            params={
                "card_type": CardType.F_MINION,
                "colors_any": (Color.PURPLE, Color.COLORLESS),
                "puts_targets_on_field": True,
            },
            official_effect=ABILITY_JP,
            official_timing="メイン",
        )
    )
    return card
