from __future__ import annotations
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from zz.effects import EffectTiming, EffectSpec, effect_once_per_turn_used
from zz.enums import AreaType, CardType, TriggerTiming

if TYPE_CHECKING:
    from zz.model import CardInstance, Context, GameState
    from zz.engine import Engine


MAX_TRIGGER_DEPTH = 50


class TriggerLoopError(RuntimeError):
    pass


@dataclass
class _SummonEntryGate:
    source: "CardInstance"
    allowed: bool | None = None


@dataclass
class _Pending:
    timing: TriggerTiming | EffectTiming
    instance: "CardInstance"
    trigger: Any
    context: "Context"
    evaluate_condition_on_resolution: bool = False
    summon_entry_gate: _SummonEntryGate | None = None


class TriggerRegistry:
    """Owns the queue of pending triggers and resolves them."""

    def __init__(self, engine: "Engine"):
        self._engine = engine
        self._queue: deque[_Pending] = deque()
        self._depth = 0

    def discard_pending(self, *, instance: "CardInstance" | None = None, trigger: Any | None = None) -> None:
        self._queue = deque(
            pending for pending in self._queue
            if not (
                (instance is None or pending.instance is instance)
                and (trigger is None or pending.trigger is trigger)
            )
        )

    def has_pending(self, *, instance: "CardInstance" | None = None, trigger: Any | None = None) -> bool:
        return any(
            (instance is None or pending.instance is instance)
            and (trigger is None or pending.trigger is trigger)
            for pending in self._queue
        )

    def invalidate_unstarted_summon(self, source: "CardInstance") -> None:
        """Keep an unstarted summon invalid even if its source later returns."""
        for pending in self._queue:
            gate = pending.summon_entry_gate
            if gate is not None and gate.source is source and gate.allowed is None:
                gate.allowed = False

    def enqueue_source_effects(self, ci: "CardInstance", timing: EffectTiming,
                               ctx: "Context", effects: list[Any], *, after_pending: bool = False) -> None:
        """Resume later source clauses in order after an interactive choice."""
        pending = []
        for effect in effects:
            if getattr(effect, "timing", None) is not timing:
                continue
            effect_ctx = (
                self._engine.capture_effect_context(ci, effect, ctx)
                if isinstance(effect, EffectSpec)
                else ctx
            )
            pending.append(_Pending(timing, ci, effect, effect_ctx, True))
        if after_pending:
            self._queue.extend(pending)
        else:
            self._queue.extendleft(reversed(pending))

    def enqueue_magic_source_clauses(self, ci: "CardInstance", ctx: "Context", clauses: list[Any], *,
                                    after_pending: bool = False) -> None:
        pending = []
        for clause in clauses:
            timing = clause.timing if isinstance(clause, EffectSpec) else clause.when
            pending.append(_Pending(timing, ci, clause, ctx, True))
        if after_pending:
            self._queue.extend(pending)
        else:
            self._queue.extendleft(reversed(pending))

    def _effect_active_in_area(self, effect: Any, ci: "CardInstance") -> bool:
        active_areas = getattr(effect, "active_areas", None)
        if active_areas is None:
            return ci.area is AreaType.FIELD
        return ci.area in active_areas

    def _trigger_active_in_area(self, ci: "CardInstance") -> bool:
        return ci.area is AreaType.FIELD

    def capture_blessing_source_effects(self, host: "CardInstance", timing: EffectTiming,
                                       ctx: "Context") -> list[_Pending]:
        """Capture granted destruction clauses while the host is still attached."""
        captured = []
        for mana in host.blessings:
            for effect in mana.card.effects:
                if (effect.timing is not timing or not effect.params.get("granted_by_blessing")
                        or not self._effect_active_in_area(effect, mana)
                        or effect_once_per_turn_used(effect, mana)):
                    continue
                if effect.condition and not effect.condition(mana, self._engine.state, ctx):
                    continue
                context = self._engine.capture_effect_context(mana, effect, ctx)
                captured.append(_Pending(timing, mana, effect, context))
        from zz.pc02 import blessing_effects

        for effect in blessing_effects(host, timing, ctx):
            if effect_once_per_turn_used(effect, host):
                continue
            if effect.condition and not effect.condition(host, self._engine.state, ctx):
                continue
            context = self._engine.capture_effect_context(host, effect, ctx)
            captured.append(_Pending(timing, host, effect, context))
        return captured

    def enqueue_captured_effects(self, captured: list[_Pending]) -> None:
        self._queue.extend(captured)

    def emit(self, timing: TriggerTiming | EffectTiming, ctx: "Context", *,
             exclude_instance: "CardInstance" | None = None,
             check_summon_entry: bool = False, forced_base_move: bool = False) -> None:
        if self._engine._terminal_game_over:
            return
        if check_summon_entry and timing is not EffectTiming.ON_SUMMON:
            raise ValueError("summon entry check requires an ON_SUMMON event")
        summon_gate = _SummonEntryGate(ctx.source) if check_summon_entry else None
        state = self._engine.state
        if timing is EffectTiming.ON_SUMMON and ctx.summon_source_area is None:
            movement = next((event for event in reversed(self._engine.zone_move_events)
                             if event.get("card") is ctx.source), None)
            if movement and movement.get("to") is AreaType.FIELD:
                ctx.summon_source_area = movement.get("from")
        switch_contexts: dict[int, Any] = {}
        switch_races: set[str] = set()
        summoned = getattr(ctx, "source", None)
        if (
            timing is EffectTiming.ON_SUMMON
            and getattr(summoned, "card", None) is not None
            and summoned.card.type is CardType.F_MINION
            and summoned.area is AreaType.FIELD
            and summoned in summoned.owner.field
        ):
            switch_races = {
                race for race in summoned.card.race_jp.split("|") if race
            }
        # Active player's permanents fire first, then opponent's
        for player in (state.active, state.opponent):
            blessing_cards = [
                blessing
                for host in player.field
                for blessing in host.blessings
            ]
            regions = (
                player.field,
                player.base,
                player.trash,
                player.hand,
                player.deck,
                player.removed,
                blessing_cards,
            )
            for region in regions:
                for ci in region:
                    # Source effects may already have resolved through the
                    # leave-zone/cast path; other listeners still receive it.
                    if ci is exclude_instance:
                        continue
                    for effect in ci.card.effects:
                        params = getattr(effect, "params", {})
                        effect_switch_races = params.get("ex02c_switch_races", ())
                        if effect_switch_races and (
                            not isinstance(effect_switch_races, (list, tuple, set, frozenset))
                            or any(not isinstance(race, str) or not race for race in effect_switch_races)
                        ):
                            raise ValueError(
                                f"invalid ex02c_switch_races on {ci.card.id}: {effect_switch_races!r}"
                            )
                        is_switch = bool(
                            switch_races
                            and ci is not summoned
                            and summoned.owner is ci.owner
                            and ci.area is AreaType.FIELD
                            and effect_switch_races
                            and switch_races.intersection(effect_switch_races)
                        )
                        if effect.timing is not timing and not is_switch:
                            continue
                        if (forced_base_move and effect.template_id != "move_to_base_rested"
                                and effect.official_timing != "常時"):
                            continue
                        # Source-timing templates declare their own event scope.
                        # Explicit listeners, evolution and Switch keep their own contracts.
                        if (timing in (EffectTiming.ON_SUMMON, EffectTiming.ON_ATTACK, EffectTiming.MOVE_TO_BASE)
                                and ci is not ctx.source and not is_switch
                                and params.get("self_event_only")):
                            continue
                        is_suppressed = getattr(
                            self._engine,
                            "is_summon_effect_suppressed",
                            self._engine.pc03_summon_effect_suppressed,
                        )
                        if ci is summoned and (
                            is_suppressed(ci, timing, effect)
                            if is_suppressed is not self._engine.pc03_summon_effect_suppressed
                            else is_suppressed(ci, timing)
                        ):
                            continue
                        # A printed summon/Switch clause is a source effect,
                        # not a listener for every summon of the same timing.
                        # Other summons may replay it only through Switch's
                        # owner, race and Field-source checks above.
                        if (timing is EffectTiming.ON_SUMMON and effect_switch_races
                                and ci is not summoned and not is_switch):
                            continue
                        effect_context = ctx
                        pending_timing = timing
                        if is_switch:
                            effect_context = switch_contexts.get(ci.iid)
                            if effect_context is None:
                                from zz.model import Context

                                effect_context = Context(
                                    controller=ci.owner,
                                    source=ci,
                                    target=ci,
                                    switch_source=ci,
                                )
                                switch_contexts[ci.iid] = effect_context
                            pending_timing = effect.timing
                        # A card's own destroy effect resolves from the destroyed source.
                        # Field/base destroy listeners must opt in with an explicit condition.
                        if timing is EffectTiming.ON_DESTROY and (
                            effect.condition is None or params.get("self_destroy_only")
                        ):
                            continue
                        if not self._effect_active_in_area(effect, ci):
                            continue
                        if isinstance(effect, EffectSpec) and effect_once_per_turn_used(effect, ci):
                            continue
                        if not self._engine.pc03_evolution_trigger_eligible(ci, effect, effect_context):
                            continue
                        if effect.condition and not effect.condition(ci, state, effect_context):
                            continue
                        effect_context = self._engine.capture_effect_context(ci, effect, effect_context)
                        self._queue.append(_Pending(pending_timing, ci, effect, effect_context,
                                                    summon_entry_gate=summon_gate))
                        should_duplicate = getattr(self._engine, "should_duplicate_summon_effect", lambda source: False)
                        if timing is EffectTiming.ON_SUMMON and ci is ctx.source and should_duplicate(ci):
                            self._queue.append(_Pending(timing, ci, effect, effect_context,
                                                        summon_entry_gate=summon_gate))
                    if timing is EffectTiming.ON_ATTACK and ci is ctx.source and ci.area is AreaType.FIELD:
                        for grant in self._engine._pc03_attack_grants:
                            if (grant["owner"] is ci.owner and ci.card.type in grant["types"]
                                    and (grant["color"] is None or self._engine._card_color(ci.card) is grant["color"])):
                                effect = grant["effect"]
                                self._queue.append(_Pending(timing, ci, effect,
                                    self._engine.capture_effect_context(ci, effect, ctx)))
                    for trig in ci.card.triggers:
                        if trig.when is not timing:
                            continue
                        is_suppressed = getattr(
                            self._engine,
                            "is_summon_effect_suppressed",
                            self._engine.pc03_summon_effect_suppressed,
                        )
                        if ci is summoned and (
                            is_suppressed(ci, timing, trig)
                            if is_suppressed is not self._engine.pc03_summon_effect_suppressed
                            else is_suppressed(ci, timing)
                        ):
                            continue
                        if not self._trigger_active_in_area(ci):
                            continue
                        if trig.condition and not trig.condition(ci, state, ctx):
                            continue
                        self._queue.append(_Pending(timing, ci, trig, ctx, summon_entry_gate=summon_gate))
                    if ci.area is AreaType.FIELD and ci.blessings:
                        from zz.pc02 import blessing_effects

                        for effect in blessing_effects(ci, timing, ctx):
                            if effect_once_per_turn_used(effect, ci):
                                continue
                            if effect.condition and not effect.condition(ci, state, ctx):
                                continue
                            context = self._engine.capture_effect_context(ci, effect, ctx)
                            self._queue.append(_Pending(timing, ci, effect, context,
                                                        summon_entry_gate=summon_gate))
            for entry in list(getattr(self._engine, "_scheduled_player_triggers", ())):
                if (
                    entry.get("owner") is not player
                    or not entry.get("active")
                    or timing not in entry.get("timings", ())
                ):
                    continue
                condition = entry.get("condition")
                source = entry["source"]
                if condition is not None and not condition(source, state, ctx):
                    continue
                effect = entry["effect"]
                effect_context = self._engine.capture_effect_context(source, effect, ctx)
                effect_context.controller = player
                self._queue.append(_Pending(timing, source, effect, effect_context))

    def resolve_all(self) -> None:
        if self._engine._terminal_game_over:
            return
        while self._queue and not self._engine._terminal_game_over:
            # An interactive source clause has left this queue for the Session.
            # Its frame remains authoritative until that choice/callback finishes.
            if any(
                frame.running_callbacks or frame.pending_clauses and (
                    frame.dispatching
                    or frame.continuation_queued and not any(
                        pending.instance is frame.source
                        and pending.trigger is frame.pending_clauses[0]
                        for pending in self._queue
                    )
                )
                for frame in self._engine._magic_cast_frames.values()
            ):
                self._depth = 0
                return
            self._depth += 1
            if self._depth > MAX_TRIGGER_DEPTH:
                raise TriggerLoopError(
                    f"trigger depth exceeded {MAX_TRIGGER_DEPTH}"
                )
            p = self._queue.popleft()
            gate = p.summon_entry_gate
            if gate is not None:
                if gate.allowed is None:
                    source_in_field = gate.source.area is AreaType.FIELD and gate.source in gate.source.owner.field
                    if source_in_field and self._engine.effective_bp(gate.source) <= 0:
                        # A nested summon can reach this checkpoint while an
                        # enclosing callback is still resolving. Run the usual
                        # state-based destruction before any summon clauses.
                        gate.allowed = False
                        self._queue.appendleft(p)
                        if self._engine._resolving_state_based_actions:
                            self._engine._destroy(gate.source, source=None)
                        else:
                            self._engine._resolve_state_based_actions()
                        continue
                    gate.allowed = source_in_field
                # Entry reactions have finished before this event starts. A
                # minion already destroyed there cannot activate its own
                # summon clauses; other listeners keep the actual summon event.
                if not gate.allowed and p.instance is gate.source and p.timing is EffectTiming.ON_SUMMON:
                    continue
            if (p.evaluate_condition_on_resolution and p.trigger.condition
                    and not p.trigger.condition(p.instance, self._engine.state, p.context)):
                self._engine.complete_magic_source_effect(p.instance, p.trigger, p.context)
                continue
            if isinstance(p.trigger, EffectSpec) and effect_once_per_turn_used(p.trigger, p.instance):
                self._engine.complete_magic_source_effect(p.instance, p.trigger, p.context)
                continue
            if (isinstance(p.trigger, EffectSpec) and p.trigger.params.get("destroy_group_once")
                    and p.instance.card.id in p.context.destroyed_group_claims):
                continue
            non_stacking_claim_key: str | None = None
            if isinstance(p.trigger, EffectSpec) and p.trigger.params.get("non_stacking_key"):
                non_stacking_claim_key = (
                    f"{p.instance.owner.side.name}:{p.trigger.params['non_stacking_key']}"
                )
                if non_stacking_claim_key in p.context.non_stacking_claims:
                    continue
            if not self._engine.pc03_evolution_trigger_eligible(p.instance, p.trigger, p.context):
                continue
            defer_choice = getattr(self._engine, "defer_trigger_choice", None)
            if defer_choice is not None:
                with self._engine.effect_target_context(p.instance, p.trigger, p.context):
                    choice_result = defer_choice(p)
                if choice_result is None:
                    self._queue.appendleft(p)
                    self._depth = 0
                    return
                if choice_result:
                    if non_stacking_claim_key is not None:
                        p.context.non_stacking_claims.add(non_stacking_claim_key)
                    self._depth = 0
                    return
            if non_stacking_claim_key is not None:
                p.context.non_stacking_claims.add(non_stacking_claim_key)
            run_callback = getattr(self._engine, "_run_effect_callback", None)
            if run_callback is None:
                record_effect = getattr(self._engine, "_record_effect_event", None)
                if record_effect is not None:
                    record_effect(p.instance, p.trigger, p.context)
                p.trigger.fn(p.instance, self._engine.state, p.context)
            else:
                record_effect = getattr(self._engine, "_record_effect_event", None)
                if record_effect is not None:
                    record_effect(p.instance, p.trigger, p.context)
                if isinstance(p.trigger, EffectSpec):
                    run_pre_target = getattr(self._engine, "_run_pre_target_effect", None)
                    if run_pre_target is not None:
                        run_pre_target(p.trigger, p.instance, p.context)
                    run_callback(p.trigger.fn, p.instance, self._engine.state, p.context, effect=p.trigger)
                else:
                    run_callback(p.trigger.fn, p.instance, self._engine.state, p.context, effect=p.trigger)
        self._depth = 0
