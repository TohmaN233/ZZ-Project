from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_09_01_04_01"
ABILITY_JP = (
    "コスト軽減：紫\n"
    "【召喚時】他の自分のミニオン1体を破壊できる。そうした場合、相手は手札2枚を選んで破棄する。\n"
    "【自分のターン】自分の種族「デーモン」を持つミニオンが破壊されるたび、"
    "相手のミニオン全てにBP-300を付与し、相手プレイヤーに1ダメージを与える。"
)
ABILITY_EN = (
    "Cost Reduction: Purple\n"
    "[When Summoned] You may destroy one other Minion you control. If you do, your opponent "
    "chooses and discards two cards from their hand.\n"
    "[On Your Turn] Whenever one of your Demon Minions is destroyed, give all opposing "
    "Minions -300 BP and deal 1 damage to the opposing Player."
)


def _purple_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or state.engine is None:
        return 0
    engine = state.engine
    return -engine.pc04_cost_reduction(source.owner, {Color.PURPLE})


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD


def _destroy_ally_and_discard(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    sacrifices = engine.select_target(
        source.owner,
        "other_ally_minion",
        0,
        1,
        filter_fn=lambda target: target is not source,
        source=source,
    )
    if not sacrifices:
        return
    sacrificed = sacrifices[0]
    engine.destroy_target(sacrificed, source)
    if sacrificed in source.owner.field:
        return
    opponent = state.players[1 - state.players.index(source.owner)]
    discard_count = min(2, len(opponent.hand))
    if not discard_count:
        return
    selected = engine.select_target(
        opponent,
        "hand_card",
        discard_count,
        discard_count,
        source=source,
    )
    for card in selected:
        engine.discard_from_hand(opponent, card)


def _own_demon_destroyed_on_owner_turn(source: CardInstance, state: Any, ctx: Context) -> bool:
    destroyed = ctx.target
    return bool(
        source.area is AreaType.FIELD
        and state.active is source.owner
        and isinstance(destroyed, CardInstance)
        and destroyed.owner is source.owner
        and destroyed is not source
        and "デーモン" in destroyed.card.race_jp.split("|")
    )


def _weaken_and_damage(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    opponent = state.players[1 - state.players.index(source.owner)]
    for target in list(opponent.field):
        engine.modify_stat(target, bp_delta=-300, duration="turn")
    engine._damage_player(opponent, 1, source=source, damage_kind="effect")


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
                _destroy_ally_and_discard,
                condition=_self_summoned,
                target_kind="other_ally_minion",
                min_targets=0,
                max_targets=1,
                optional=True,
                params={
                    "exclude_source": True,
                    "protection_operation": "destroy",
                    "opponent_chooses_hand_discard": 2,
                    "followup_target_kind": "hand_card",
                    "followup_max_targets": 2,
                    "followup_target_chooser": "opponent",
                },
                official_effect=(
                    "他の自分のミニオン1体を破壊できる。そうした場合、相手は手札2枚を選んで破棄する。"
                ),
                official_timing="召喚時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_DESTROY,
                _weaken_and_damage,
                condition=_own_demon_destroyed_on_owner_turn,
                params={"race": "デーモン", "damage_target": "opponent_player"},
                official_effect=(
                    "自分の種族「デーモン」を持つミニオンが破壊されるたび、"
                    "相手のミニオン全てにBP-300を付与し、相手プレイヤーに1ダメージを与える。"
                ),
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
        ]
    )
    return card
