from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_08_01_04_00"
ABILITY_JP = (
    "コスト軽減：紫\n"
    "【自分のターン】相手のミニオンが1体以上破壊されるたび、カードを1枚引く。\n"
    "【自分のターン】このカードが「コア」の加護を受けている場合、"
    "自分のミニオンが1体以上破壊されるたび、相手は手札を1枚破棄する。"
)
ABILITY_EN = (
    "Cost Reduction: Purple\n"
    "[On Your Turn] Whenever one or more opposing Minions are destroyed, draw one card.\n"
    "[On Your Turn] If this Minion has Core, whenever one or more of your Minions are "
    "destroyed, your opponent chooses and discards one card from their hand."
)
CORE_ID = "colorless_00_00_04_03"


def _purple_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if source is not target or state.engine is None:
        return 0
    engine = state.engine
    return -engine.pc04_cost_reduction(source.owner, {Color.PURPLE})


def _destroyed_group(ctx: Context) -> list[CardInstance]:
    group = getattr(ctx, "destroyed_group", None)
    if isinstance(group, (tuple, list)) and group:
        return [target for target in group if isinstance(target, CardInstance)]
    return [ctx.target] if isinstance(ctx.target, CardInstance) else []


def _representative(group: list[CardInstance], eligible: list[CardInstance], ctx: Context) -> bool:
    if not eligible:
        return False
    return ctx.target is min(eligible, key=lambda target: target.iid)


def _opponent_destroyed_on_owner_turn(source: CardInstance, state: Any, ctx: Context) -> bool:
    group = _destroyed_group(ctx)
    opposing = [target for target in group if target.owner is not source.owner]
    return bool(
        source.area is AreaType.FIELD
        and state.active is source.owner
        and opposing
        and _representative(group, opposing, ctx)
    )


def _draw_for_opponent_destruction(source: CardInstance, state: Any, _ctx: Context) -> None:
    state.engine.draw(source.owner, 1)


def _own_destruction_with_core(source: CardInstance, state: Any, ctx: Context) -> bool:
    group = _destroyed_group(ctx)
    own = [target for target in group if target.owner is source.owner]
    has_core = any(blessing.card.id == CORE_ID for blessing in source.blessings)
    return bool(
        source.area is AreaType.FIELD
        and state.active is source.owner
        and has_core
        and own
        and _representative(group, own, ctx)
    )


def _opponent_discards_one(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    opponent = state.players[1 - state.players.index(source.owner)]
    if not opponent.hand:
        return
    targets = engine.select_target(opponent, "hand_card", 1, 1, source=source)
    if targets:
        engine.discard_from_hand(opponent, targets[0])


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
                EffectTiming.ON_DESTROY,
                _draw_for_opponent_destruction,
                condition=_opponent_destroyed_on_owner_turn,
                params={"destroy_group_once": True, "destroyed_controller": "opponent"},
                official_effect="相手のミニオンが1体以上破壊されるたび、カードを1枚引く。",
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_DESTROY,
                _opponent_discards_one,
                condition=_own_destruction_with_core,
                target_kind="hand_card",
                params={"destroy_group_once": True, "destroyed_controller": "owner",
                        "target_chooser": "opponent"},
                official_effect="自分のミニオンが1体以上破壊されるたび、相手は手札を1枚破棄する。",
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
        ]
    )
    return card
