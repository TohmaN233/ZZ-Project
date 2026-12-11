from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_04_01_04_00"


def _yellow_evoker_mana_count(owner: Any, engine: Any) -> int:
    return sum(
        1
        for mana in owner.base
        if mana.card.type is CardType.B_MINION
        and "エヴォーカー" in mana.card.race_jp.split("|")
        and engine._mana_color_of(mana) is Color.YELLOW
    )


def _self_summoned(source: CardInstance, state: Any, ctx: Context) -> bool:
    engine = state.engine
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and engine is not None
        and _yellow_evoker_mana_count(source.owner, engine) >= 2
    )


def _put_cost_two_minion_from_deck(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    if _yellow_evoker_mana_count(source.owner, engine) < 2:
        return
    chosen = engine.select_target(source.owner, "deck_card", 1, 1, source=source)
    if chosen:
        put_on_field = getattr(engine, "put_field_minion_from_deck", None)
        if put_on_field is None:
            raise RuntimeError("Engine.put_field_minion_from_deck is required for Angela")
        put_on_field(source.owner, chosen[0], source=source, rested=False)
    engine.rng.shuffle(source.owner.deck)


def _other_own_minion_entered(source: CardInstance, _state: Any, ctx: Context) -> bool:
    entrant = ctx.source
    return (
        source.area is AreaType.FIELD
        and entrant is not source
        and isinstance(entrant, CardInstance)
        and entrant.owner is source.owner
        and entrant.card.type in (CardType.F_MINION, CardType.B_MINION)
    )


def _buff_own_yellow_and_colorless_minions(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    for target in list(source.owner.field):
        if target.card.type not in (CardType.F_MINION, CardType.B_MINION):
            continue
        if engine._card_color(target.card) in (Color.YELLOW, Color.COLORLESS):
            engine.modify_stat(target, bp_delta=100, duration="permanent")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_SUMMON,
            fn=_put_cost_two_minion_from_deck,
            condition=_self_summoned,
            target_kind="deck_card",
            min_targets=1,
            max_targets=1,
            params={
                "card_type": "F_MINION",
                "colors_any": ("YELLOW", "COLORLESS"),
                "min_cost": 2,
                "max_cost": 2,
                "exclude_tokens": True,
                "puts_targets_on_field": True,
                "field_entry_source_area": "deck",
            },
            official_effect="自分の種族「エヴォーカー」を持つ黄マナが2つ以上ある場合、自分はデッキの中からコスト2の、黄または無色のフィールド・ミニオンカード1枚を出す。その後、自分のデッキをシャッフルする。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_ENTER_FIELD,
            fn=_buff_own_yellow_and_colorless_minions,
            condition=_other_own_minion_entered,
            official_effect="他の自分のミニオンがフィールドに出るたび、自分の黄または無色のミニオン全てにBP+100を付与する。",
            official_timing="常時",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
