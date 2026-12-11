from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_08_01_04_00"
QUALIFYING_RACES = frozenset({"BS", "ハンター"})


def _white_free_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if (
        source is not target
        or source.area is not AreaType.HAND
        or source.owner is not target.owner
    ):
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} cost reduction requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.WHITE})


def _rested_minions(ctx: Context) -> list[CardInstance]:
    value = ctx.target
    if isinstance(value, CardInstance):
        targets = [value]
    elif isinstance(value, (list, tuple)):
        targets = list(value)
    else:
        raise RuntimeError(f"{CARD_ID} rest event requires Minions, received {type(value).__name__}")
    if any(not isinstance(target, CardInstance) for target in targets):
        raise RuntimeError(f"{CARD_ID} rest event contains a non-card target")
    return targets


def _qualifying_own_minion_rested(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return (
        source.area is AreaType.FIELD
        and any(
            target is not source
            and target.owner is source.owner
            and target.card.type in (CardType.F_MINION, CardType.B_MINION)
            and bool(QUALIFYING_RACES.intersection(target.card.race_jp.split("|")))
            for target in _rested_minions(ctx)
        )
    )


def _rest_mana_and_refresh_self(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} rest trigger requires an Engine")
    targets = engine.select_target(
        source.owner,
        "ally_mana",
        0,
        1,
        source=source,
        filter_fn=lambda mana: not mana.rested,
    )
    if not targets:
        return
    engine.rest_target(targets[0])
    engine.refresh_target(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "コスト軽減：白\n"
        "【常時】\n"
        "他の自分の種族「BS」または「ハンター」を持つミニオンがレストするたび、"
        "自分のマナ1つをレストできる。そうした場合、このミニオンをアクティブにする。"
    )
    card.cost_aura = _white_free_cost_reduction
    card.effects.append(
        EffectSpec(
            timing=EffectTiming.ON_REST,
            fn=_rest_mana_and_refresh_self,
            condition=_qualifying_own_minion_rested,
            target_kind="ally_mana",
            min_targets=0,
            max_targets=1,
            optional=True,
            params={"only_active": True},
            official_effect=(
                "他の自分の種族「BS」または「ハンター」を持つミニオンがレストするたび、"
                "自分のマナ1つをレストできる。そうした場合、このミニオンをアクティブにする。"
            ),
            official_timing="常時",
            active_areas=(AreaType.FIELD,),
        )
    )
    return card
