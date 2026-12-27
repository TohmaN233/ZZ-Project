from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Keyword
from zz.ex03_helpers import is_on_field, opponent_of
from zz.ex04_cards._shard2_local import always_opponent_targetable, engine_of, self_on_field
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_09_01_EX04_00"
_GRANT = "自分のミニオン全てに［再起］と「【自分のターン】このミニオンがバトルに勝利するたび、相手のプレイヤーに1ダメージを与える。」を付与する。"
_OTHER = "他の自分のミニオンがバトルに勝利するたび、このミニオンをアクティブにする。"
_GRANTED = "【自分のターン】このミニオンがバトルに勝利するたび、相手のプレイヤーに1ダメージを与える。"


def _granted_damage(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not self_on_field(source, ctx) or state.active is not source.owner:
        return
    engine._damage_player(opponent_of(state, source.owner), 1, source=source)


def _grant(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not self_on_field(source, ctx):
        return
    effect = EffectSpec(
        EffectTiming.ON_BATTLE_WIN,
        _granted_damage,
        condition=lambda source, state, ctx: (
            self_on_field(source, ctx)
            and state.active is source.owner
            and "ex04_zero_two_win_damage" in source.flags
        ),
        active_areas=(AreaType.FIELD,),
        official_effect=_GRANTED,
        official_timing="自分のターン",
    )
    for minion in list(source.owner.field):
        if not is_on_field(minion):
            continue
        engine.add_keyword(minion, Keyword.REAWAKEN, duration="permanent")
        minion.flags.add("ex04_zero_two_win_damage")
        if any(getattr(item, "official_effect", None) == _GRANTED for item in minion.card.effects):
            continue
        from zz.ex04_cards._shard2_local import grant_instance_effect

        grant_instance_effect(minion, effect, ability_note=_GRANTED, duration="field")


def _other_won(source: CardInstance, state: Any, ctx: Context) -> bool:
    winner = ctx.source
    return (
        is_on_field(source)
        and isinstance(winner, CardInstance)
        and winner is not source
        and winner.owner is source.owner
        and state.active is source.owner
    )


def _refresh(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = engine_of(state)
    if engine is not None and is_on_field(source):
        engine.refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend([
        EffectSpec(
            EffectTiming.ON_MORPH,
            _grant,
            condition=lambda source, _state, ctx: self_on_field(source, ctx),
            active_areas=(AreaType.FIELD,),
            official_effect=_GRANT,
            official_timing="変身時",
        ),
        EffectSpec(
            EffectTiming.ON_BATTLE_WIN,
            _refresh,
            condition=_other_won,
            active_areas=(AreaType.FIELD,),
            official_effect=_OTHER,
            official_timing="自分のターン",
        ),
    ])
    card.effect_targetable = always_opponent_targetable
    return card
