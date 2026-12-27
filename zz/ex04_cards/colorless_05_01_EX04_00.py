from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.ex03_helpers import has_race, is_on_field
from zz.ex04_cards._shard2_local import engine_of, has_morph_trigger, is_colored
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_05_01_EX04_00"
_RETURN = "お互いの【変身時】を持つミニオン全てを手札に戻す。"
_REENTER = "自分の種族「仮面」を持つ有色のミニオンがいる場合、このカードをフィールドに出す。この効果は重複しない。"
_KEY = "ex04_eternal_reenter"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and is_on_field(source)


def _return_morph_minions(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not _self_summoned(source, state, ctx):
        return
    for player in state.players:
        for ci in list(player.field):
            if ci is source or not is_on_field(ci) or not has_morph_trigger(ci):
                continue
            engine.return_to_hand(ci, source=source, effect_controller=source.owner)


def _can_reenter(source: CardInstance, state: Any, _ctx: Context) -> bool:
    engine = engine_of(state)
    if engine is None or state.active is not source.owner:
        return False
    if source.area is not AreaType.TRASH or source not in source.owner.trash:
        return False
    return any(
        is_on_field(ci)
        and has_race(ci, "仮面")
        and ci.card.type is CardType.F_MINION
        and is_colored(engine, ci.card)
        for ci in source.owner.field
    )


def _reenter(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not _can_reenter(source, state, _ctx):
        return
    engine.summon_from_trash(source.owner, source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend([
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _return_morph_minions,
            condition=_self_summoned,
            active_areas=(AreaType.FIELD,),
            official_effect=_RETURN,
            official_timing="召喚時",
        ),
        EffectSpec(
            EffectTiming.TURN_END,
            _reenter,
            condition=_can_reenter,
            active_areas=(AreaType.TRASH,),
            params={"non_stacking_key": _KEY, "source_enters_field": True},
            official_effect=_REENTER,
            official_timing="自分のターン終了時",
            official_condition="トラッシュ",
        ),
    ])
    return card
