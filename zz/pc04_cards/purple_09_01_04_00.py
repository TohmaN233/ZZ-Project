from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_09_01_04_00"
ABILITY_JP = (
    "コスト軽減：紫\n"
    "【自分のターン】自分の他のBSミニオンが1体以上破壊されるたび、"
    "自分のベースのマナ1つを破壊できる。そうした場合、その破壊されたミニオン全てをレスト状態で出す。"
    "この効果は重複しない。\n"
    "【加護時】自分の他のミニオン1体を破壊する。そうした場合、"
    "そのミニオン以外の自分のトラッシュにあるミニオンカード3枚を手札に戻す。"
)
ABILITY_EN = (
    "Cost Reduction: Purple\n"
    "[On Your Turn] Whenever one or more of your other BS Minions are destroyed, you may "
    "destroy one of your Base Mana. If you do, put those destroyed Minions onto the Field "
    "in the Rest State. This effect cannot stack.\n"
    "[When Blessed] Destroy one other Minion you control. If you do, return three other "
    "Minion cards from your Trash to your hand."
)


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


def _qualifying_bs_destructions(source: CardInstance, state: Any, ctx: Context) -> list[CardInstance]:
    return [
        target
        for target in _destroyed_group(ctx)
        if target.owner is source.owner
        and target is not source
        and "BS" in target.card.race_jp.split("|")
        and target.card.type in (CardType.F_MINION, CardType.B_MINION)
    ]


def _bs_group_destroyed_on_owner_turn(source: CardInstance, state: Any, ctx: Context) -> bool:
    qualifying = _qualifying_bs_destructions(source, state, ctx)
    return bool(
        source.area is AreaType.FIELD
        and state.active is source.owner
        and qualifying
        and ctx.target is min(qualifying, key=lambda target: target.iid)
    )


def _resurrect_destroyed_bs_group(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    if not any(target in source.owner.trash for target in _qualifying_bs_destructions(source, state, _ctx)):
        return
    if not engine._eligible_targets(source.owner, "ally_base", source=source):
        return
    spent = engine.select_target(source.owner, "ally_base", 0, 1, source=source)
    if not spent:
        return
    _ctx.destroyed_group_claims.add(source.card.id)
    engine._eject_base_card(source.owner, spent[0], reason="destroy")
    destroyed_group = getattr(_ctx, "destroyed_group", None)
    group = (
        [target for target in destroyed_group if isinstance(target, CardInstance)]
        if isinstance(destroyed_group, (tuple, list)) and destroyed_group
        else [target for target in _qualifying_bs_destructions(source, state, _ctx)]
    )
    for target in group:
        if (
            target.owner is source.owner
            and target.card.type is CardType.F_MINION
            and "BS" in target.card.race_jp.split("|")
            and target in source.owner.trash
        ):
            engine.summon_from_trash(source.owner, target, rested=True)


def _self_blessed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return source.area is AreaType.FIELD and ctx.source is source and ctx.target in source.blessings


def _destroy_own_minion_and_recover(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    sacrifices = engine.select_target(
        source.owner,
        "other_ally_minion",
        1,
        1,
        source=source,
    )
    if not sacrifices:
        return
    sacrificed = sacrifices[0]
    engine.destroy_target(sacrificed, source)
    if sacrificed in source.owner.field:
        return
    recovered = engine.select_target(
        source.owner,
        "trash_minion",
        3,
        3,
        filter_fn=lambda target: target is not sacrificed,
        source=source,
    )
    for target in recovered:
        engine.add_to_hand(source.owner, target, from_area=AreaType.TRASH)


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
                _resurrect_destroyed_bs_group,
                condition=_bs_group_destroyed_on_owner_turn,
                target_kind="ally_base",
                min_targets=0,
                max_targets=1,
                optional=True,
                params={"destroy_group_once": True, "destroy_one_base_mana": True,
                        "field_entries_from_destroyed_group": "BS"},
                official_effect=(
                    "自分の他のBSミニオンが1体以上破壊されるたび、自分のベースのマナ1つを破壊できる。"
                    "そうした場合、その破壊されたミニオン全てをレスト状態で出す。"
                ),
                official_timing="自分のターン",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.ON_BLESS,
                _destroy_own_minion_and_recover,
                condition=_self_blessed,
                target_kind="other_ally_minion",
                min_targets=1,
                max_targets=1,
                params={
                    "exclude_source": True,
                    "protection_operation": "destroy",
                    "followup_target_kind": "trash_minion",
                    "followup_max_targets": 3,
                    "followup_exclude_first_targets": True,
                    "trashes_up_to": 3,
                },
                official_effect=(
                    "自分の他のミニオン1体を破壊する。そうした場合、そのミニオン以外の"
                    "自分のトラッシュにあるミニオンカード3枚を手札に戻す。"
                ),
                official_timing="加護時",
                active_areas=(AreaType.FIELD,),
            ),
        ]
    )
    return card
