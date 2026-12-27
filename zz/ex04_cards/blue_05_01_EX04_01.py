from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import is_on_field
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_05_01_EX04_01"
OFFICIAL = "相手のミニオン1体をレスト状態でベースに移動させる。"


def _self_on_field(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and is_on_field(source)


def _move_rested(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(source):
        return
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    if targets:
        engine.move_targets_to_base_asking_owners(targets[:1], rested=True, source=source)


def _clause(timing: EffectTiming, label: str, *, self_only: bool) -> EffectSpec:
    params: dict[str, Any] = {"moves_targets_to_base": True, "protection_operation": "move"}
    if self_only:
        params["self_event_only"] = True
    return EffectSpec(
        timing,
        _move_rested,
        condition=_self_on_field,
        target_kind="enemy_minion",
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
        colors=(Color.BLUE,),
        races=("仮面",),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」を持つ青のミニオンに変身できる。",
    )
    card.effects.extend([
        _clause(EffectTiming.ON_ATTACK, "アタック時", self_only=True),
        _clause(EffectTiming.ON_MORPH, "変身時", self_only=False),
    ])
    return card
