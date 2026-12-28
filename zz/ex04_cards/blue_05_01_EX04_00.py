from __future__ import annotations

from copy import copy
from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import is_on_field, opponent_of
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_05_01_EX04_00"
OFFICIAL = "相手のミニオンの数と同じになるように、「仮面ライダーオーズ ガタキリバ コンボ」を出す。"


def _self_on_field(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and is_on_field(source)


def _copy_until_counts_match(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    opponent = opponent_of(state, source.owner)
    needed = len(opponent.field) - len(source.owner.field)
    if needed <= 0:
        return
    copies = [copy(source.card) for _ in range(needed)]
    for card in copies:
        card.is_token = False
    engine.create_field_minions(source.owner, copies, source=source)


def _clause(timing: EffectTiming, label: str, *, self_only: bool) -> EffectSpec:
    # Matching the opponent can never exceed the field cap or require replacements.
    params: dict[str, Any] = {}
    if self_only:
        params["self_event_only"] = True
    return EffectSpec(
        timing,
        _copy_until_counts_match,
        condition=_self_on_field,
        active_areas=(AreaType.FIELD,),
        template_id="create_field_minions",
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
        colors=(Color.BLUE,),
        races=("仮面",),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」を持つ青のミニオンに変身できる。",
    )
    card.effects.extend([
        _clause(EffectTiming.ON_SUMMON, "召喚時", self_only=True),
        _clause(EffectTiming.ON_MORPH, "変身時", self_only=False),
    ])
    return card
