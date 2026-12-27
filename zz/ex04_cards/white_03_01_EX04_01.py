from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex03_helpers import is_on_field, opponent_of
from zz.ex04_cards._shard2_local import engine_of, enqueue_effect, self_on_field
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_03_01_EX04_01"
_SELECT = "自分のミニオン1体を選択する。そのミニオンと同じBPの相手のミニオン1体を除外する。"


def _banish_same_bp(timing: EffectTiming, label: str):
    group = "ex04_biting_shark_banish"

    def _fn(source: CardInstance, state: Any, ctx: Context) -> None:
        engine = engine_of(state)
        if engine is None or not is_on_field(source):
            return
        chosen = engine.select_target(source.owner, "ally_minion", 1, 1, source=source)
        if not chosen or not is_on_field(chosen[0]) or chosen[0].owner is not source.owner:
            return
        bp = engine.effective_bp(chosen[0])
        opponent = opponent_of(state, source.owner)
        if not any(is_on_field(ci) and engine.effective_bp(ci) == bp for ci in opponent.field):
            return
        follow = EffectSpec(
            timing,
            _banish_chosen,
            condition=lambda ci, _st, _c: is_on_field(ci),
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            params={
                "min_bp": bp,
                "max_bp": bp,
                "protection_operation": "banish",
                "announcement_group": group,
            },
            official_effect=_SELECT,
            official_timing=label,
            active_areas=(AreaType.FIELD,),
        )
        enqueue_effect(source, state, follow, timing, ctx)

    return _fn


def _banish_chosen(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None or not is_on_field(source):
        return
    targets = engine.select_target(source.owner, "enemy_minion", 1, 1, source=source)
    for target in targets:
        if is_on_field(target) and target.owner is not source.owner:
            engine.banish_target(target, source=source, effect_controller=source.owner)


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
                _banish_same_bp(timing, label),
                condition=lambda source, _state, ctx: self_on_field(source, ctx),
                target_kind="ally_minion",
                min_targets=1,
                max_targets=1,
                params={"announcement_group": "ex04_biting_shark_banish"},
                official_effect=_SELECT,
                official_timing=label,
                active_areas=(AreaType.FIELD,),
            )
        )
    return card
