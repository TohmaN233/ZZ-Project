from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color, Keyword
from zz.ex03_helpers import has_race, is_on_field
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context, card_color
from zz.pc01 import _card_from_row


CARD_ID = "green_04_01_EX04_00"
OFFICIAL = "自分はデッキの中から種族「仮面」と[加護]を持つ緑のベース・ミニオンカード1枚をレスト状態でベースに置く。その後、デッキをシャッフルする。"


def _self_event(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and is_on_field(source)


def _matching_base(engine: Any, card: CardInstance) -> bool:
    return (
        card.card.type is CardType.B_MINION
        and card_color(card.card) is Color.GREEN
        and has_race(card, "仮面")
        and engine.has_keyword(card, Keyword.KAGO)
    )


def _place_then_shuffle(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    targets = engine.select_target(
        source.owner,
        "deck_base_minion",
        0,
        1,
        filter_fn=lambda card: _matching_base(engine, card),
        source=source,
    )
    if targets:
        replace_iid = engine.select_base_replacement_iid(source.owner, source)
        engine.place_from_deck_to_base(
            source.owner,
            targets[0],
            rested=True,
            replace_base_iid=replace_iid,
        )
    engine.rng.shuffle(source.owner.deck)


def _clause(timing: EffectTiming, label: str, *, self_only: bool) -> EffectSpec:
    params: dict[str, Any] = {
        "color": Color.GREEN,
        "race": "仮面",
        "required_keyword": Keyword.KAGO,
        "card_type": CardType.B_MINION,
        "puts_targets_on_base": True,
    }
    if self_only:
        params["self_event_only"] = True
    return EffectSpec(
        timing,
        _place_then_shuffle,
        condition=_self_event,
        target_kind="deck_base_minion",
        min_targets=0,
        max_targets=1,
        active_areas=(AreaType.FIELD,),
        params=params,
        official_effect=OFFICIAL,
        official_timing=label,
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_damage_morph(
        card,
        colors=(Color.GREEN,),
        races=("仮面",),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」を持つ緑のミニオンに変身できる。",
    )
    card.effects.extend([
        _clause(EffectTiming.ON_SUMMON, "召喚時", self_only=True),
        _clause(EffectTiming.ON_MORPH, "変身時", self_only=False),
    ])
    return card
