from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex04_helpers import clone_effect_for_copied_morph, has_morph_trigger
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "yellow_06_01_EX04_01"
SUMMON_TEXT = "BP300以下のミニオン全てを、ランダムにデッキの下に戻す。この効果で自分のミニオンを戻した場合、自分はカードを1枚引く。"
COPY_TEXT = "このミニオンがミニオン1体の【変身時】効果を発揮する。この効果はターンに1回だけ発揮する。"
COPY_FLAG = "turn:ex04_thouser_copied_morph"


def _self_summoned(source, _state, ctx) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD and source in source.owner.field


def _can_copy(source, state, ctx) -> bool:
    engine = getattr(state, "engine", None)
    return bool(
        engine is not None
        and state.active is source.owner
        and ctx.source is source
        and getattr(ctx, "damage_amount", 0) > 0
        and source.area is AreaType.FIELD
        and source in source.owner.field
        and COPY_FLAG not in source.flags
        and any(
            minion.area is AreaType.FIELD and has_morph_trigger(minion)
            for player in state.players
            for minion in player.field
        )
    )


def _return_low_bp(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    pool = [
        minion
        for player in state.players
        for minion in list(player.field)
        if minion.area is AreaType.FIELD and engine.effective_bp(minion) <= 300
    ]
    engine.rng.shuffle(pool)
    returned_own = False
    for minion in pool:
        if minion.area is not AreaType.FIELD or minion not in minion.owner.field:
            continue
        owner = minion.owner
        if not engine.return_to_deck(minion, source=source, to_bottom=True):
            continue
        # A successful return counts even when a token vanishes on leaving Field.
        if owner is source.owner:
            returned_own = True
    if returned_own:
        engine.draw(source.owner, 1)


def _copy_morph(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if (
        engine is None
        or COPY_FLAG in source.flags
        or source.area is not AreaType.FIELD
        or source not in source.owner.field
    ):
        return
    chosen = engine.select_target(source.owner, "any_minion", 0, 1, source=source)
    if not chosen or not isinstance(chosen[0], CardInstance):
        return
    morph_effects = [
        effect for effect in chosen[0].card.effects if getattr(effect, "timing", None) is EffectTiming.ON_MORPH
    ]
    if not morph_effects:
        return
    source.flags.add(COPY_FLAG)
    engine.triggers.enqueue_source_effects(
        source,
        EffectTiming.ON_MORPH,
        Context(controller=source.owner, source=source),
        [clone_effect_for_copied_morph(effect) for effect in morph_effects],
        after_pending=True,
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _return_low_bp,
            condition=_self_summoned,
            params={"self_event_only": True, "all_targets": True, "max_bp": 300},
            official_effect=SUMMON_TEXT,
            official_timing="召喚時",
        )
    )
    for timing in (EffectTiming.ON_DAMAGE_PLAYER, EffectTiming.ON_DAMAGE_FORCE):
        card.effects.append(
            EffectSpec(
                timing,
                _copy_morph,
                condition=_can_copy,
                target_kind="any_minion",
                min_targets=1,
                max_targets=1,
                params={
                    "has_any_timing": (EffectTiming.ON_MORPH,),
                    "once_per_turn_flag": COPY_FLAG,
                    "announcement_group": "ex04_thouser_copy_morph",
                },
                official_effect=COPY_TEXT,
                official_timing="自分のターン",
            )
        )
    return card
