from __future__ import annotations

from copy import copy
from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_06_01_04_01"
AMBUSH_ID = "green_01_02_04_00"
AMBUSH_COST_MARKER = "turn:pc04_brigante_ambush_zero_cost:"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _own_turn_start(source: CardInstance, state: Any, _ctx: Context) -> bool:
    return source.area is AreaType.FIELD and state.active is source.owner


def _make_ambush_free_this_turn(card: CardInstance, state: Any) -> None:
    granted_turn = state.turn
    granted_side = card.owner.side
    marker = f"{AMBUSH_COST_MARKER}{granted_turn}"
    card.flags.add(marker)
    card.card = copy(card.card)
    original_aura = card.card.cost_aura

    def _zero_cost_for_granting_turn(source: CardInstance, target: CardInstance, current_state: Any):
        if (
            source is target
            and target.owner.side is granted_side
            and target.area is AreaType.HAND
            and marker in target.flags
            and current_state.turn == granted_turn
        ):
            return {}
        return original_aura(source, target, current_state) if original_aura is not None else 0

    card.card.cost_aura = _zero_cost_for_granting_turn


def _search_ambush(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    chosen = engine.select_target(
        source.owner,
        "deck_card",
        0,
        1,
        filter_fn=lambda candidate: candidate.card.id == AMBUSH_ID,
        source=source,
    )
    if not chosen:
        return
    card = chosen[0]
    source.owner.deck.remove(card)
    engine.reveal_card(source.owner, card, "deck_search")
    added = engine.add_to_hand(source.owner, card, from_area=AreaType.DECK)
    engine.rng.shuffle(source.owner.deck)
    if added:
        _make_ambush_free_this_turn(card, state)
        engine.record_status_applied(card, "buff")


def _self_wins_battle_on_own_turn(source: CardInstance, state: Any, ctx: Context) -> bool:
    loser = ctx.target
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and state.active is source.owner
        and isinstance(loser, CardInstance)
        and loser.owner is not source.owner
        and loser.card.type in (CardType.F_MINION, CardType.B_MINION)
    )


def _damage_player_and_forces(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    amount = max(0, engine.effective_dp(source) - 2)
    if amount <= 0:
        return
    opponent = state.players[1 - state.players.index(source.owner)]
    engine._damage_player(opponent, amount, source=source, damage_kind="minion_dp")
    for force in opponent.forces:
        if not force.destroyed:
            engine._damage_force(force, amount, source=source, damage_kind="minion_dp")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【召喚時】＆【自分のターン開始時】\\n"
        "自分はデッキの中から「ブリガンテの要撃」1枚を公開して手札に加えることができる。"
        "その後、自分のデッキをシャッフルし、このターン中、そのカードのコストを0にする。\\n"
        "【自分のターン】\\n"
        "このミニオンがバトルに勝利するたび、このミニオンのDPから2点引いた分のDPによるダメージを、"
        "相手のプレイヤーと相手のフォース全てに与える。"
    )
    card.ability_en = (
        '[When Summoned] & [At the Start of Your Turn] You may search your deck for one "Pregator\'s Ambush", '
        "reveal it to your opponent and add it to your hand. Then shuffle your deck, and that card's cost becomes 0 for this turn.\\n"
        "[On Your Turn] Whenever this Minion wins a battle against another Minion, deal DP damage equal to this Minion's DP minus 2 "
        "to your opponent's Life and all of your opponent's Forces."
    )
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_SUMMON,
            fn=_search_ambush,
            condition=_self_summoned,
            target_kind="deck_card",
            min_targets=0,
            max_targets=1,
            optional=True,
            params={"card_id": AMBUSH_ID, "card_type": "MAGIC"},
            official_effect=(
                "デッキから「ブリガンテの要撃」1枚を公開して手札に加えることができる。"
                "その後、デッキをシャッフルし、このターン中、そのカードのコストを0にする。"
            ),
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.TURN_START,
            fn=_search_ambush,
            condition=_own_turn_start,
            target_kind="deck_card",
            min_targets=0,
            max_targets=1,
            optional=True,
            params={"card_id": AMBUSH_ID, "card_type": "MAGIC"},
            official_effect=(
                "デッキから「ブリガンテの要撃」1枚を公開して手札に加えることができる。"
                "その後、デッキをシャッフルし、このターン中、そのカードのコストを0にする。"
            ),
            official_timing="自分のターン開始時",
            active_areas=(AreaType.FIELD,),
        ),
        EffectSpec(
            timing=EffectTiming.ON_BATTLE_WIN,
            fn=_damage_player_and_forces,
            condition=_self_wins_battle_on_own_turn,
            official_effect=(
                "このミニオンがバトルに勝利するたび、このミニオンのDPから2点引いた分のDPによるダメージを、"
                "相手のプレイヤーと相手のフォース全てに与える。"
            ),
            official_timing="自分のターン",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
