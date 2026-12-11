from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming, build_effect
from zz.enums import CardType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_03_02_04_04"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _make_selected_minion_block(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(
        source.owner,
        "enemy_minion",
        0,
        1,
        source=source,
    )
    if not targets:
        return
    # The granted attack effect runs from its attacking Minion; TriggerRegistry
    # carries that Minion as ctx.source when resolving ON_ATTACK.
    attacker = getattr(_ctx, "source", None)
    if not isinstance(attacker, CardInstance) or attacker.owner is not source.owner:
        raise RuntimeError(f"{CARD_ID} attack effect lost its attacking Minion context")
    engine.refresh_target(targets[0])
    require_blocker = getattr(engine, "require_current_battle_blocker", None)
    if require_blocker is None:
        raise RuntimeError(
            f"{CARD_ID} requires Engine.require_current_battle_blocker for battle-scoped blocking"
        )
    require_blocker(attacker=attacker, target=targets[0])


def _grant_attack_effect(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    attack_effect = EffectSpec(
        timing=EffectTiming.ON_ATTACK,
        fn=_make_selected_minion_block,
        condition=lambda attacker, _state, _ctx: attacker.owner is source.owner,
        target_kind="enemy_minion",
        min_targets=0,
        max_targets=1,
        optional=True,
        official_effect=(
            "相手のミニオン1体を選択できる。そうした場合、そのミニオンをアクティブにして、"
            "このバトル中に必ずブロックさせる。"
        ),
        official_timing="アタック時",
    )
    engine.apply_pc03_temporary_attack_grant(
        source=source,
        context=_ctx,
        target_color=Color.WHITE,
        target_types=(CardType.F_MINION,),
        effect=attack_effect,
        duration="turn",
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。このターン中、自分の白のミニオン全てに"
        "「【アタック時】相手のミニオン1体を選択できる。そうした場合、そのミニオンをアクティブにして、"
        "このバトル中に必ずブロックさせる。」を与える。その後、このカードを除外する。"
    )
    card.effects.extend((
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=_grant_attack_effect,
            condition=_self_cast,
            official_effect="このターン中、自分の白のミニオン全てに指定の【アタック時】効果を与える。",
            official_timing="メイン",
        ),
        EffectSpec(
            timing=EffectTiming.ON_CAST_MAGIC,
            fn=lambda source, state, _ctx: state.engine.banish_resolving_magic(source),
            condition=_self_cast,
            official_effect="このカードを除外する。",
            official_timing="メイン",
        ),
    ))
    return card
