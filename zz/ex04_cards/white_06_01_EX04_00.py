from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import is_on_field
from zz.ex04_cards._shard2_local import engine_of, protect_self_from_opponent_destroy, self_on_field
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_06_01_EX04_00"
_SELECT = "このミニオンをアクティブにする。その後、相手のミニオン1体を選択する。そのミニオンをアクティブにして、このターン中、そのミニオンは必ずブロックする。"


def _refresh_first(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = engine_of(state)
    if engine is not None and is_on_field(source):
        engine.refresh_target(source)


def _force_block(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not self_on_field(source, ctx):
        return
    if source.rested:
        engine.refresh_target(source)
    targets = engine.select_target(source.owner, "enemy_minion", 0, 1, source=source)
    for target in targets:
        if not is_on_field(target) or target.owner is source.owner:
            continue
        engine.refresh_target(target)
        target.flags.add("turn:must_block")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_damage_morph(
        card,
        colors=(Color.WHITE,),
        races=("仮面",),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」を持つ白のミニオンに変身できる。",
    )
    for timing, label in ((EffectTiming.ON_SUMMON, "召喚時"), (EffectTiming.ON_MORPH, "変身時")):
        card.effects.append(
            EffectSpec(
                timing,
                _force_block,
                condition=lambda source, _state, ctx: self_on_field(source, ctx),
                pre_target_fn=_refresh_first,
                target_kind="enemy_minion",
                min_targets=1,
                max_targets=1,
                official_effect=_SELECT,
                official_timing=label,
                active_areas=(AreaType.FIELD,),
            )
        )
    card.effect_protection = protect_self_from_opponent_destroy
    return card
