from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_08_01_04_00"
CHAIN_ID = "blue_04_02_04_00"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _search_chain(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    chosen = engine.select_target(source.owner, "deck_card", 0, 1, source=source)
    if not chosen:
        return
    card = chosen[0]
    source.owner.deck.remove(card)
    engine.reveal_card(source.owner, card, "deck_search")
    added = engine.add_to_hand(source.owner, card, from_area=AreaType.DECK)
    engine.rng.shuffle(source.owner.deck)
    if added:
        engine.set_cost_to_zero_for_turn(card)


def _own_costly_magic_used(source: CardInstance, state: Any, ctx: Context) -> bool:
    used = ctx.source
    return (
        source.area is AreaType.FIELD
        and state.active is source.owner
        and isinstance(used, CardInstance)
        and used.owner is source.owner
        and used.card.type is CardType.MAGIC
        and sum(used.card.cost.values()) >= 4
    )


def _damage_once(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    copies = [item for item in source.owner.field if item.area is AreaType.FIELD and item.card.id == CARD_ID]
    if source.iid == min(item.iid for item in copies):
        opponent = state.players[1 - state.players.index(source.owner)]
        engine._damage_player(opponent, 1, source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_en = (
        "[When Summoned] You may search your deck for one \"Virche's Chain\", "
        "reveal it to your opponent, add it to your hand, then shuffle your deck. "
        "That card's cost becomes 0 for this turn.\n"
        "[On Your Turn] Whenever you use a Magic with an original cost of 4 or higher, "
        "deal 1 damage to the opponent Player. This effect cannot stack."
    )
    card.effects.extend(
        [
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _search_chain,
                condition=_self_summoned,
                target_kind="deck_card",
                min_targets=0,
                max_targets=1,
                optional=True,
                params={"card_id": CHAIN_ID, "card_type": "MAGIC"},
                official_effect="自分はデッキの中から「バーチェの鎖」1枚を公開して手札に加えることができる。その後、自分のデッキをシャッフルし、このターン中、そのカードのコストを0にする。",
                official_timing="召喚時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_CARD_USED,
                _damage_once,
                condition=_own_costly_magic_used,
                official_effect="自分が本来のコスト4以上のマジックを使用するたび、相手プレイヤーに1ダメージを与える。この効果は重複しない。",
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
        ]
    )
    return card
