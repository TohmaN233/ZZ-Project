from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_07_01_04_00"
CORE_ID = "colorless_00_00_04_03"
ABILITY_JP = (
    "コスト軽減：紫\n"
    "【召喚時】「コア」以外の[加護]が付与されているミニオン全てと、"
    "【変形時】を持つミニオン全てを破壊する。\n"
    "【常時】相手のミニオン全ては「コア」以外の[加護]を付与できない。"
)
ABILITY_EN = (
    "Cost Reduction: Purple\n"
    "[When Summoned] Destroy all Minions that have received a Blessing other than Core, "
    "and all Minions with a [When Transformed] ability.\n"
    "[Passive] Your opponent's Minions cannot receive Blessings other than Core."
)


def _purple_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or state.engine is None:
        return 0
    engine = state.engine
    return -engine.pc04_cost_reduction(source.owner, {Color.PURPLE})


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _destroy_matching_minions(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    for target in engine._eligible_targets(source.owner, "any_minion"):
        has_non_core_blessing = any(blessing.card.id != CORE_ID for blessing in target.blessings)
        has_transform_trigger = any(effect.timing is EffectTiming.ON_TRANSFORM for effect in target.card.effects)
        if has_non_core_blessing or has_transform_trigger:
            engine.destroy_target(target, source)


def _continuous_marker(_source: CardInstance, _state: Any, _ctx: Context) -> None:
    # The shared blessing legality path consumes this marker (see shared change request).
    return None


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    card.ability_en = ABILITY_EN
    card.cost_aura = _purple_cost_reduction
    card.effects.extend(
        [
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _destroy_matching_minions,
                condition=_self_summoned,
                params={"destroys_all_matching_minions": True},
                official_effect=(
                    "「コア」以外の[加護]が付与されているミニオン全てと、"
                    "【変形時】を持つミニオン全てを破壊する。"
                ),
                official_timing="召喚時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.CONTINUOUS,
                _continuous_marker,
                params={
                    "forbid_opponent_non_core_blessing": True,
                    "core_card_id": CORE_ID,
                },
                official_effect="相手のミニオン全ては「コア」以外の[加護]を付与できない。",
                official_timing="常時",
                active_areas=(AreaType.FIELD,),
            ),
        ]
    )
    return card
