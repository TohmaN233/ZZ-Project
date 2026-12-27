from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex04_helpers import has_morph_trigger
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "colorless_02_01_EX04_00"
SUMMON_TEXT = "自分の手札にある種族「仮面」を持つカードを好きな枚数デッキの下に戻す。その後、自分は同じ枚数のカードを引く。"
LISTEN_TEXT = "自分の【変身時】を持つミニオンが破壊されるたび、そのカードを手札に戻す。"


def _self_summoned(source, _state, ctx) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD and source in source.owner.field


def _return_any_then_draw(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    chosen = engine.select_target(source.owner, "hand_card", 0, 10, source=source)
    returned = [card for card in chosen if card in source.owner.hand]
    for card in returned:
        engine.return_hand_card_to_deck_bottom(source.owner, card, source=source)
    if returned and source.area is AreaType.FIELD and source in source.owner.field:
        engine.draw(source.owner, len(returned))


def _own_morph_destroyed(source, _state, ctx) -> bool:
    target = ctx.target
    return (
        source.area is AreaType.FIELD
        and source in source.owner.field
        and isinstance(target, CardInstance)
        and target.owner is source.owner
        and target.area is AreaType.TRASH
        and target in target.owner.trash
        and has_morph_trigger(target)
    )


def _return_destroyed(source, state, ctx) -> None:
    engine = getattr(state, "engine", None)
    target = ctx.target
    if (
        engine is None
        or source.area is not AreaType.FIELD
        or source not in source.owner.field
        or not isinstance(target, CardInstance)
        or target.area is not AreaType.TRASH
        or target not in target.owner.trash
    ):
        return
    engine.add_to_hand(target.owner, target, from_area=AreaType.TRASH)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend(
        [
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _return_any_then_draw,
                condition=_self_summoned,
                target_kind="hand_card",
                min_targets=0,
                max_targets=10,
                optional=True,
                params={"self_event_only": True, "race": "仮面", "allow_variable_targets": True},
                official_effect=SUMMON_TEXT,
                official_timing="召喚時",
            ),
            EffectSpec(
                EffectTiming.ON_DESTROY,
                _return_destroyed,
                condition=_own_morph_destroyed,
                official_effect=LISTEN_TEXT,
                official_timing="常時",
            ),
        ]
    )
    return card
