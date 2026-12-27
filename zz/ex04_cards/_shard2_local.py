"""Card-local helpers for EX04 shard 2. Not a card module (leading underscore)."""

from __future__ import annotations

from copy import copy
from typing import Any, Callable

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color, Keyword
from zz.ex03_helpers import has_race, is_on_field, opponent_of
from zz.ex04_helpers import blessing_host, has_morph_trigger, has_summon_or_morph_trigger
from zz.model import CardInstance, Context, card_color


def engine_of(state: Any):
    return getattr(state, "engine", None)


def field_minions(player: Any) -> list[CardInstance]:
    return [
        ci for ci in player.field
        if ci.area is AreaType.FIELD and ci.card.type is CardType.F_MINION
    ]


def total_cost(card: Any) -> int:
    return sum(card.cost.values())


def is_colored(engine: Any, card: Any) -> bool:
    if engine is not None and hasattr(engine, "_card_is_colored"):
        return bool(engine._card_is_colored(card))
    return card_color(card) is not Color.COLORLESS


def self_on_field(source: CardInstance, ctx: Context) -> bool:
    return ctx.source is source and is_on_field(source)


def cost_reduction_when_outnumbered(amount: int) -> Callable[[CardInstance, CardInstance, Any], int]:
    def aura(source: CardInstance, target: CardInstance, state: Any) -> int:
        if source is not target or source.area is not AreaType.HAND or source.owner is not target.owner:
            return 0
        if getattr(state, "active", None) is not source.owner:
            return 0
        own = len(field_minions(source.owner))
        opponent = opponent_of(state, source.owner)
        if len(field_minions(opponent)) > own:
            return -amount
        return 0

    return aura


def rested_own_turn_targetable(target: CardInstance, source: CardInstance | None, state: Any) -> bool:
    blocked = (
        target.rested
        and is_on_field(target)
        and getattr(state, "active", None) is target.owner
        and source is not None
        and source.owner is not target.owner
    )
    return not blocked


def own_turn_opponent_targetable(target: CardInstance, source: CardInstance | None, state: Any) -> bool:
    blocked = (
        is_on_field(target)
        and getattr(state, "active", None) is target.owner
        and source is not None
        and source.owner is not target.owner
    )
    return not blocked


def always_opponent_targetable(target: CardInstance, source: CardInstance | None, _state: Any) -> bool:
    blocked = is_on_field(target) and source is not None and source.owner is not target.owner
    return not blocked


def protect_self_from_opponent_destroy(
    protector: CardInstance,
    target: CardInstance,
    operation: str,
    state: Any,
) -> bool:
    return (
        protector is target
        and operation == "destroy"
        and is_on_field(target)
        and getattr(state, "active", None) is target.owner
    )


def banish_from_trash(engine: Any, ci: CardInstance) -> bool:
    owner = ci.owner
    if ci.area is not AreaType.TRASH or ci not in owner.trash:
        return False
    owner.trash.remove(ci)
    engine._reset_card_zone_state(ci)
    ci.area = AreaType.REMOVED
    owner.removed.append(ci)
    engine._record_zone_move(ci, AreaType.TRASH, AreaType.REMOVED, cause="banish")
    return True


def enqueue_effect(
    host: CardInstance,
    state: Any,
    effect: EffectSpec,
    timing: EffectTiming,
    ctx: Context | None = None,
) -> None:
    engine = engine_of(state)
    if engine is None or host.owner is None:
        return
    engine.triggers.enqueue_source_effects(
        host,
        timing,
        ctx or Context(controller=host.owner, source=host),
        [effect],
        after_pending=True,
    )


def _card_with_granted_entries(base: Any, entries: list[tuple[str, EffectSpec, str]]) -> Any:
    granted = copy(base)
    granted.cost = dict(granted.cost)
    granted.keywords = list(granted.keywords)
    granted.effects = list(granted.effects)
    granted.triggers = list(granted.triggers)
    ability = granted.ability_jp or ""
    for _duration, effect, note in entries:
        granted.effects.append(effect)
        if note and note not in ability:
            ability = ability + "\n" + note
    granted.ability_jp = ability
    return granted


def rebuild_granted_overlay(target: CardInstance) -> None:
    """Rebuild this instance from the saved Card plus remaining grant entries."""
    base = getattr(target, "_ex04_granted_base_card", None)
    if base is None:
        return
    entries = list(getattr(target, "_ex04_granted_entries", ()) or ())
    if not entries:
        target.card = base
        target.flags.discard("ex04_granted_card_overlay")
        target.flags.discard("turn:ex04_granted_card_overlay")
        for name in ("_ex04_granted_base_card", "_ex04_granted_entries"):
            try:
                delattr(target, name)
            except AttributeError:
                pass
        return
    target._ex04_granted_entries = entries
    target.card = _card_with_granted_entries(base, entries)


def grant_instance_effect(
    target: CardInstance,
    effect: EffectSpec,
    *,
    ability_note: str,
    duration: str = "field",
) -> None:
    """Attach a granted clause to this instance without mutating the registry Card.

    Entries keep their own duration. Turn end drops only turn entries. Zone reset
    restores the saved Card and clears every entry.
    """
    if duration not in {"turn", "field"}:
        raise ValueError(f"unsupported grant duration: {duration!r}")
    if not hasattr(target, "_ex04_granted_base_card"):
        target._ex04_granted_base_card = target.card
    entries = list(getattr(target, "_ex04_granted_entries", ()) or ())
    entries.append((duration, effect, ability_note))
    target._ex04_granted_entries = entries
    target.card = _card_with_granted_entries(target._ex04_granted_base_card, entries)
    if duration == "turn":
        target.flags.add("turn:ex04_granted_card_overlay")
    else:
        target.flags.add("ex04_granted_card_overlay")


def battle_win_player_damage_effect(*, official_effect: str) -> EffectSpec:
    def _cond(source: CardInstance, state: Any, ctx: Context) -> bool:
        return self_on_field(source, ctx) and state.active is source.owner

    def _fn(source: CardInstance, state: Any, _ctx: Context) -> None:
        engine = engine_of(state)
        if engine is None or not is_on_field(source):
            return
        engine._damage_player(opponent_of(state, source.owner), 1, source=source)

    return EffectSpec(
        EffectTiming.ON_BATTLE_WIN,
        _fn,
        condition=_cond,
        active_areas=(AreaType.FIELD,),
        official_effect=official_effect,
        official_timing="自分のターン",
    )


def host_won_battle(source: CardInstance, _state: Any, ctx: Context) -> bool:
    host = blessing_host(source)
    return host is not None and ctx.source is host


def has_mask_mana(owner: Any) -> bool:
    return any(
        ci.area is AreaType.BASE and ci in owner.base and has_race(ci, "仮面")
        for ci in owner.base
    )


def morph_or_summon_trigger(ci: CardInstance) -> bool:
    return has_summon_or_morph_trigger(ci) or has_morph_trigger(ci)


def add_keyword_if_missing(card: Any, keyword: Keyword) -> None:
    if keyword not in card.keywords:
        card.keywords.append(keyword)
