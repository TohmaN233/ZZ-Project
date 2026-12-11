from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_04_01_04_01"
FAN_ID = "yellow_02_02_04_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _in_field_at_turn_start(source: CardInstance, _state: Any, _ctx: Context) -> bool:
    return source.area is AreaType.FIELD


def _search_fan(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    chosen = engine.select_target(
        source.owner,
        "deck_card",
        0,
        1,
        filter_fn=lambda candidate: candidate.card.id == FAN_ID,
        source=source,
    )
    if not chosen:
        return
    card = chosen[0]
    engine.reveal_card(source.owner, card, "deck_search")
    added = engine.add_to_hand(source.owner, card, from_area=AreaType.DECK)
    engine.rng.shuffle(source.owner.deck)
    if added:
        engine.set_cost_to_zero_for_turn(card)


def _buff_selected_yellow_minion(source: CardInstance, _state: Any, ctx: Context) -> bool:
    target = ctx.target
    return (
        source.area is AreaType.FIELD
        and ctx.controller is source.owner
        and getattr(_state, "active", None) is source.owner
        and isinstance(target, CardInstance)
        and target.owner is source.owner
        and target.card.type.name in {"F_MINION", "B_MINION"}
        and _state.engine._card_color(target.card) is Color.YELLOW
    )


def _apply_once_per_turn_buff(source: CardInstance, state: Any, ctx: Context) -> None:
    target = ctx.target
    if not isinstance(target, CardInstance):
        return
    marker = "turn:pc04_whitecat_selection_buff"
    if marker in target.flags:
        return
    target.flags.add(marker)
    state.engine.modify_stat(target, bp_delta=200, dp_delta=1, duration="turn")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_en = (
        '[When Summoned] / [At the Start of Your Turn] You may search your Deck for one Cathleen\'s Fan, '
        "reveal it to your opponent, add it to your hand, then shuffle your Deck. "
        "That card's cost becomes 0 for this turn.\n"
        "[On Your Turn] Whenever one of your Yellow Minions is selected by one of your effects, "
        "it gets +200 BP and +1 DP for this turn. This effect does not stack."
    )
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_SUMMON,
            fn=_search_fan,
            condition=_self_summoned,
            target_kind="deck_card",
            min_targets=0,
            max_targets=1,
            optional=True,
            params={"card_id": FAN_ID, "card_type": "MAGIC"},
            official_effect="自分はデッキの中から「ホワイトキャットの扇」1枚を公開して手札に加えることができる。その後、自分のデッキをシャッフルし、このターン中、そのカードのコストを0にする。",
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.TURN_START,
            fn=_search_fan,
            condition=_in_field_at_turn_start,
            target_kind="deck_card",
            min_targets=0,
            max_targets=1,
            optional=True,
            params={"card_id": FAN_ID, "card_type": "MAGIC"},
            official_effect="自分はデッキの中から「ホワイトキャットの扇」1枚を公開して手札に加えることができる。その後、自分のデッキをシャッフルし、このターン中、そのカードのコストを0にする。",
            official_timing="自分のターン開始時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_EFFECT_TARGETED,
            fn=_apply_once_per_turn_buff,
            condition=_buff_selected_yellow_minion,
            official_effect="自分の黄のミニオンが自分の効果で選択されるたび、このターン中、そのミニオンをBP+200/DP+1する。この効果は重複しない。",
            official_timing="自分のターン",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
