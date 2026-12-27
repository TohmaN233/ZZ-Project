from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex03_helpers import has_race, is_on_field
from zz.ex04_cards._shard2_local import engine_of, grant_instance_effect
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_04_02_EX04_00"
_CAST = (
    "このターン中、自分の種族「仮面」を持つミニオン1体をBP+500/DP+1し、"
    "「このミニオンがバトルに勝利するたび、このミニオンをアクティブにする。」を与える。"
)
_GRANT = "このミニオンがバトルに勝利するたび、このミニオンをアクティブにする。"
_FLAG = "turn:ex04_breaking_impact_refresh"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _granted_refresh(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not is_on_field(source) or ctx.source is not source:
        return
    if _FLAG not in source.flags:
        return
    engine.refresh_target(source)


def _apply(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None:
        return
    targets = engine.select_target(
        source.owner,
        "ally_minion",
        1,
        1,
        filter_fn=lambda target: is_on_field(target) and has_race(target, "仮面"),
        source=source,
    )
    if not targets:
        return
    target = targets[0]
    if not is_on_field(target) or target.owner is not source.owner or not has_race(target, "仮面"):
        return
    engine.modify_stat(target, bp_delta=500, dp_delta=1, duration="turn")
    target.flags.add(_FLAG)
    if any(effect.official_effect == _GRANT for effect in target.card.effects):
        return
    grant_instance_effect(
        target,
        EffectSpec(
            EffectTiming.ON_BATTLE_WIN,
            _granted_refresh,
            condition=lambda ci, _st, ctx: ctx.source is ci and is_on_field(ci) and _FLAG in ci.flags,
            active_areas=(AreaType.FIELD,),
            official_effect=_GRANT,
            official_timing="常時",
        ),
        ability_note=_GRANT,
        duration="turn",
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _apply,
            condition=_self_cast,
            target_kind="ally_minion",
            min_targets=1,
            max_targets=1,
            params={"race": "仮面"},
            official_effect=_CAST,
            official_timing="メイン／フラッシュ",
            active_areas=(AreaType.RESOLVING,),
        )
    )
    return card
