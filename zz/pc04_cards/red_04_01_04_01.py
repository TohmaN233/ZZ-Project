from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_04_01_04_01"
CARD_BATTLER_RACE = "カードバトラー"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _self_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    return (
        ctx.source is source
        and source.area is AreaType.FIELD
        and state.active is source.owner
    )


def _search_card_battler_base_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} search requires an Engine")
    choices = engine.select_target(
        source.owner,
        "deck_base_minion",
        0,
        1,
        filter_fn=lambda candidate: (
            candidate.card.type is CardType.B_MINION
            and CARD_BATTLER_RACE in candidate.card.race_jp.split("|")
        ),
        source=source,
    )
    if not choices:
        return
    chosen = choices[0]
    source.owner.deck.remove(chosen)
    engine.reveal_card(source.owner, chosen, "deck_search")
    engine.add_to_hand(source.owner, chosen, from_area=AreaType.DECK)
    engine.rng.shuffle(source.owner.deck)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_SUMMON,
            fn=_search_card_battler_base_minion,
            condition=_self_summoned,
            target_kind="deck_base_minion",
            min_targets=0,
            max_targets=1,
            optional=True,
            params={"race": CARD_BATTLER_RACE, "card_type": CardType.B_MINION},
            official_effect=(
                "デッキの中から種族「カードバトラー」を持つベース・ミニオンカード1枚を公開して"
                "手札に加えることができる。その後、デッキをシャッフルする。"
            ),
            official_timing="召喚時",
            active_areas=(AreaType.FIELD,),
        ),
        build_effect(
            "force_block",
            EffectTiming.ON_ATTACK,
            condition=_self_attacks,
            target_kind=None,
            official_effect="相手は必ずブロックする。",
            official_timing="アタック時",
            active_areas=(AreaType.FIELD,),
        ),
    ))
    return card
