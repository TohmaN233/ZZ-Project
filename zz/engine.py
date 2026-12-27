from __future__ import annotations
import random
from contextlib import contextmanager
from copy import copy, deepcopy
from typing import Optional, Callable, Iterable, Any

from zz.enums import AreaType, CardType, Color, Keyword, Phase, Side, Step, TriggerTiming
from zz import keyword_rules
from zz.effects import TEAM_ARMOR_FLAG, EffectTiming, EffectSpec, StatusPolarity, effect_once_per_turn_used
from zz.model import (Action, AttackTarget, Card, CardInstance, Context,
                       ForceInstance, GameState, MagicCastFrame, Player,
                       card_color, mana_color_of)
from zz.triggers import TriggerRegistry


HAND_CAP = 10
BASE_CAP = 10
FIELD_CAP = 5
LIFE_CAP = 10
MAX_TURNS_SAFETY = 100


def _is_printed_summon_timing(official_timing: object) -> bool:
    """Accept unlabeled and compound summon timings such as 召喚時＆スイッチ.

    Continuous, evolution, and Switch headers stay exempt even when the rest of
    the label mentions 召喚時.
    """
    if official_timing in (None, "召喚時"):
        return True
    if not isinstance(official_timing, str) or "召喚時" not in official_timing:
        return False
    return not official_timing.strip().startswith(("常時", "進化", "スイッチ：", "スイッチ:"))


class IllegalActionError(Exception):
    """Raised when a requested game action is not legal in the current state."""


class GameOver(Exception):
    def __init__(self, winner: Optional[Player], reason: str):
        self.winner = winner
        self.reason = reason
        super().__init__(reason)


class _GrantedForceAbilitySource:
    """Force-passive adapter whose lifetime is tied to one field minion."""

    def __init__(self, source: CardInstance, force: Any):
        self.source = source
        self.force = force
        self.owner = source.owner

    @property
    def destroyed(self) -> bool:
        return self.source.area is not AreaType.FIELD or self.source not in self.owner.field

    @property
    def rested(self) -> bool:
        return False


def _scheduled_damage_target_matches(source: CardInstance, _state: Any, ctx: Context) -> bool:
    if getattr(ctx, "damage_amount", 0) <= 0:
        return False
    target = ctx.target
    return target is source.owner or (
        isinstance(target, ForceInstance) and target.owner is source.owner
    )


def _resolve_scheduled_damage_place_core(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        return
    entry = next(
        (
            item
            for item in engine._scheduled_player_triggers
            if item["source"] is source and item["active"]
        ),
        None,
    )
    effect = None if entry is None else entry["effect"]
    amount = 1 if effect is None else int(effect.params.get("place_outside_base_amount", 1))
    rested = False if effect is None else bool(effect.params.get("place_outside_base_rested", False))
    owner = getattr(ctx, "controller", None) or source.owner
    from zz.ex03_helpers import place_cores_to_base

    place_cores_to_base(source, state, amount, rested=rested, owner=owner)


class Engine:
    def __init__(self, state: GameState, rng: random.Random):
        self.state = state
        self.state.engine = self
        self.rng = rng
        self.triggers = TriggerRegistry(self)
        self._policies: list = [None, None]   # filled by set_policies
        # Passive modifiers: list of (kind, fn) registered by Forces
        self._passive_modifiers: list[tuple[str, Callable]] = []
        self.pending_force_base_choices: list[ForceInstance] = []
        self.public_reveals: list[tuple[Player, CardInstance, str]] = []
        self.visual_events: list[dict[str, Any]] = []
        self.effect_events: list[tuple[CardInstance, Any, Context | None]] = []
        self.destroy_events: list[CardInstance] = []
        self.zone_move_events: list[dict[str, Any]] = []
        self.ignore_hand_cap = False
        self.defer_force_base_choice: Callable[[Player], bool] = lambda player: False
        self.defer_blessing_base_choice: Callable[[Player], bool] = lambda player: False
        self.defer_trigger_choice: Callable[[Any], bool | None] | None = None
        self.defer_source_effect_choice: Callable[[CardInstance, Any, Context], bool | None] | None = None
        self.pending_blessing_returns: list[tuple[CardInstance, CardInstance]] = []
        self._player_damage_reduction: dict[int, int] = {}
        self._player_damage_reduction_blocked: set[int] = set()
        self._force_damage_reduction: dict[int, int] = {}
        self._force_damage_reduction_blocked: set[int] = set()
        self._player_healing_blocked: set[int] = set()
        self._force_healing_blocked: set[int] = set()
        self._next_player_life_damage_prevention: set[str] = set()
        self._turn_target_restrictions: list[dict[str, Any]] = []
        self._scheduled_force_damage_reductions: list[dict[str, Any]] = []
        self._effect_resolution_depth = 0
        self._action_lock_serial = 0
        self._magic_cast_frames: dict[int, MagicCastFrame] = {}
        self._terminal_game_over = False
        self._pending_rest_minions: list[CardInstance] = []
        self._pending_rest_forces: list[ForceInstance] = []
        self._morph_redirects: dict[int, CardInstance] = {}
        self._active_attack_target_ctx: tuple[CardInstance, AttackTarget] | None = None
        self._pending_destroy_events: list[tuple[CardInstance, Context]] = []
        self._flushing_destroy_events = False
        self._resolving_state_based_actions = False
        self._delayed_turn_end_effects: list[tuple[Player, Callable[[], None]]] = []
        self.standby_resolution_pending: Callable[[], bool] = lambda: False
        self._pending_standby_player: Player | None = None
        self._pending_standby_step: Step | None = None
        self._continuing_standby = False
        self._pending_end_player: Player | None = None
        self._pending_end_hooks_done = False
        self._turn_stat_modifiers: list[dict[str, Any]] = []
        self._pc03_attack_grants: list[dict[str, Any]] = []
        self._turn_refresh_minion_buffs: list[dict[str, Any]] = []
        self._turn_magic_color_restrictions: list[tuple[Player, frozenset[Color]]] = []
        self._scheduled_player_triggers: list[dict[str, Any]] = []
        self.observed_action_profile_by_player_side: dict[str, dict[str, int]] = {}

    def __deepcopy__(self, memo: dict[int, Any]) -> "Engine":
        import copy

        clone = self.__class__.__new__(self.__class__)
        memo[id(self)] = clone
        for key, value in self.__dict__.items():
            setattr(clone, key, copy.deepcopy(value, memo))
        if hasattr(clone, "triggers") and hasattr(clone.triggers, "_engine"):
            clone.triggers._engine = clone
        self._rebind_cloned_force_passives(clone, memo)
        self._rebind_cloned_turn_end_effects(clone, memo)
        return clone

    def clone_for_simulation(self) -> "Engine":
        import copy

        history_event_keys = {
            "public_reveals",
            "visual_events",
            "effect_events",
            "destroy_events",
            "zone_move_events",
        }
        clone = self.__class__.__new__(self.__class__)
        memo: dict[int, Any] = {id(self): clone}
        for key, value in self.__dict__.items():
            if key in history_event_keys:
                setattr(clone, key, [])
            else:
                setattr(clone, key, copy.deepcopy(value, memo))
        if hasattr(clone, "triggers") and hasattr(clone.triggers, "_engine"):
            clone.triggers._engine = clone
        self._rebind_cloned_force_passives(clone, memo)
        self._rebind_cloned_turn_end_effects(clone, memo)
        return clone

    def _rebind_cloned_turn_end_effects(self, clone: "Engine", memo: dict[int, Any]) -> None:
        """Turn-end callbacks capture a specific board, sometimes their own countdown."""
        if not self._delayed_turn_end_effects:
            return
        import copy
        from types import CellType, FunctionType

        effects = []
        for player, callback in self._delayed_turn_end_effects:
            if isinstance(callback, FunctionType) and (callback.__closure__ or callback.__defaults__ or callback.__kwdefaults__):
                if id(callback) not in memo:
                    original_cells = callback.__closure__ or ()
                    cells = tuple(memo.setdefault(id(cell), CellType()) for cell in original_cells)
                    bound = FunctionType(callback.__code__, callback.__globals__, callback.__name__,
                                         closure=cells or None)
                    memo[id(callback)] = bound  # A countdown can schedule itself again.
                    for old, new in zip(original_cells, cells):
                        new.cell_contents = copy.deepcopy(old.cell_contents, memo)
                    bound.__defaults__ = copy.deepcopy(callback.__defaults__, memo)
                    bound.__kwdefaults__ = copy.deepcopy(callback.__kwdefaults__, memo)
                    bound.__qualname__ = callback.__qualname__
                callback = memo[id(callback)]
            else:
                callback = copy.deepcopy(callback, memo)
            effects.append((memo[id(player)], callback))
        clone._delayed_turn_end_effects = effects

    def _rebind_cloned_force_passives(self, clone: "Engine", memo: dict[int, Any]) -> None:
        """Recreate Force closures with cloned owners and engine, preserving order."""
        original_forces = {id(force): force for player in self.state.players for force in player.forces}
        callbacks = clone._passive_modifiers
        clone._passive_modifiers = []
        for kind, callback in callbacks:
            start = len(clone._passive_modifiers)
            source_iid = getattr(callback, "_granted_force_source_iid", None)
            force_iid = getattr(callback, "_force_iid", None)
            if source_iid is not None:
                sources = [ci for player in clone.state.players for ci in player.field if ci.iid == source_iid]
                if len(sources) != 1:
                    raise RuntimeError(f"cloned Force passive has unknown source {source_iid}")
                source = sources[0]
                flags = [flag for flag in source.flags if flag.startswith("granted_force_ability:")]
                if len(flags) != 1:
                    raise RuntimeError(f"cloned Force passive has invalid source flags for {source_iid}")
                clone._register_granted_force_ability(source, flags[0].split(":", 1)[1])
            elif force_iid is not None:
                original = original_forces.get(force_iid)
                force = memo.get(force_iid)
                if original is None or force is None or force.force.passive is None:
                    raise RuntimeError(f"cloned Force passive has unknown Force {force_iid}")
                force.force.passive(force, clone)
            else:
                clone._passive_modifiers.append((kind, callback))
                continue
            if len(clone._passive_modifiers) != start + 1 or clone._passive_modifiers[-1][0] != kind:
                raise RuntimeError(f"cloned Force passive changed kind {kind}")

    def _enter_effect_resolution(self) -> None:
        self._effect_resolution_depth += 1

    def _leave_effect_resolution(self, *, flush: bool = True) -> None:
        self._effect_resolution_depth = max(0, self._effect_resolution_depth - 1)
        if flush and self._effect_resolution_depth == 0 and not self._terminal_game_over:
            if self.pending_blessing_returns:
                return
            self._resolve_state_based_actions()
            self._flush_pending_destroy_events()
            self._resolve_state_based_actions()
            self._flush_pending_rest_events()

    def _flush_pending_rest_events(self) -> None:
        if self._terminal_game_over:
            return
        if not self._pending_rest_minions and not self._pending_rest_forces:
            return
        if self._pending_rest_minions:
            rested = tuple(self._pending_rest_minions)
            self._pending_rest_minions.clear()
            self.triggers.emit(
                EffectTiming.ON_REST,
                Context(controller=self.state.active, target=rested),
            )
        if self._pending_rest_forces:
            rested_forces = tuple(self._pending_rest_forces)
            self._pending_rest_forces.clear()
            self.triggers.emit(
                EffectTiming.ON_FORCE_RESTED,
                Context(controller=self.state.active, target=rested_forces),
            )
        if self.triggers._depth == 0:
            self.triggers.resolve_all()

    def _resolve_triggers_if_idle(self) -> None:
        if self._effect_resolution_depth == 0:
            self.triggers.resolve_all()

    def _run_effect_callback(self, fn: Callable, *args, effect: Any = None) -> None:
        previous_contract = getattr(self, "_effect_target_contract", None)
        self._effect_target_contract = (args[0], effect, args[2]) if isinstance(effect, EffectSpec) else None
        source = args[0]
        frame = self._magic_cast_frames.get(getattr(source, "iid", None))
        source_clause = frame is not None and any(clause is effect for clause in frame.pending_clauses)
        if source_clause:
            frame.running_callbacks += 1
        self._enter_effect_resolution()
        callback_completed = False
        try:
            fn(*args)
            callback_completed = True
        except GameOver:
            self.finish_magic_casts_on_game_over()
            raise
        else:
            if source_clause:
                self.complete_magic_source_effect(source, effect, args[2])
        finally:
            self._effect_target_contract = previous_contract
            try:
                self._leave_effect_resolution(flush=callback_completed)
            finally:
                if source_clause and self._magic_cast_frames.get(source.iid) is frame:
                    frame.running_callbacks -= 1
                    self._finish_magic_cast_if_ready(frame)

    BATTLE_DOUBLE_MAGIC_FLAG = "battle:double_magic_effects"
    BATTLE_HAND_CARD_MIN_COST_PREFIX = "battle:hand_card_min_original_cost:"
    TURN_COLORED_MINIONS_CANNOT_ATTACK_OR_BLOCK_FLAG = "turn:ex03_colored_minions_cannot_attack_or_block"
    TURN_MAGIC_ONLY_YELLOW_FLAG = "turn:ex03_magic_only_yellow"

    def grant_battle_double_magic(self, player: Player) -> None:
        """Cause the given player's Magic effects to activate twice during the current battle."""
        if player not in self.state.players:
            raise ValueError("player is not part of this game state")
        player.flags.add(self.BATTLE_DOUBLE_MAGIC_FLAG)

    def apply_turn_colored_minion_action_lock(self, player: Player) -> None:
        """Prevent player's colored Minions from attacking or blocking until end of turn."""
        if player not in self.state.players:
            raise ValueError("player is not part of this game state")
        player.flags.add(self.TURN_COLORED_MINIONS_CANNOT_ATTACK_OR_BLOCK_FLAG)
        for ci in player.field:
            if (
                ci.area is AreaType.FIELD
                and ci.card.type in (CardType.F_MINION, CardType.B_MINION)
                and self._card_color(ci.card) is not Color.COLORLESS
            ):
                self.record_status_applied(ci, "debuff")

    def apply_turn_magic_color_restriction(
        self,
        player: Player,
        allowed_colors: Iterable[Color],
    ) -> None:
        """Restrict player's Magic casts to allowed_colors until end of turn."""
        if player not in self.state.players:
            raise ValueError("player is not part of this game state")
        allowed = frozenset(allowed_colors)
        self._turn_magic_color_restrictions.append((player, allowed))
        if allowed == frozenset({Color.YELLOW}):
            player.flags.add(self.TURN_MAGIC_ONLY_YELLOW_FLAG)

    def grant_turn_refresh_minion_buff(
        self,
        player: Player,
        *,
        races_any: Iterable[str],
        bp_delta: int,
        dp_delta: int,
        source: CardInstance | None = None,
    ) -> None:
        """Buff own Minions of races_any whenever they become active during this turn."""
        if player not in self.state.players:
            raise ValueError("player is not part of this game state")
        races = tuple(race for race in races_any if race)
        if not races:
            raise ValueError("refresh buff requires at least one qualifying race")
        self._turn_refresh_minion_buffs.append({
            "owner": player,
            "races": races,
            "bp_delta": bp_delta,
            "dp_delta": dp_delta,
            "source_card_id": None if source is None else source.card.id,
            "source_card_iid": None if source is None else source.iid,
            "source_name": "Turn refresh buff" if source is None else source.card.name_jp,
        })

    def grant_next_opponent_turn_damage_place_core(
        self,
        player: Player,
        *,
        source: CardInstance,
        amount: int = 1,
        rested: bool = False,
    ) -> None:
        """Schedule a next-opponent-turn trigger placing Core(s) when Life/Force takes damage."""
        if player not in self.state.players or not isinstance(source, CardInstance):
            raise ValueError("scheduled damage-core trigger requires a valid player and source card")
        effect = EffectSpec(
            EffectTiming.ON_DAMAGE_PLAYER,
            _resolve_scheduled_damage_place_core,
            params={
                "place_outside_base_amount": int(amount),
                "place_outside_base_rested": bool(rested),
            },
            official_effect="自分のプレイヤーかフォースにダメージを与えられるたび、「コア」1つをベースに置く。",
            official_timing="次の相手のターン中",
        )
        self._scheduled_player_triggers.append({
            "owner": player,
            "source": source,
            "effect": effect,
            "timings": (EffectTiming.ON_DAMAGE_PLAYER, EffectTiming.ON_DAMAGE_FORCE),
            "condition": _scheduled_damage_target_matches,
            "active": False,
            "kind": "damage_place_core",
            "amount": int(amount),
        })

    def restrict_battle_hand_card_min_cost(self, player: Player, min_cost: int) -> None:
        """Prevent player from using hand cards with printed original total cost >= min_cost this battle."""
        if player not in self.state.players:
            raise ValueError("player is not part of this game state")
        if isinstance(min_cost, bool) or not isinstance(min_cost, int) or min_cost < 0:
            raise ValueError(f"min_cost must be a non-negative int, got {min_cost!r}")
        player.flags.add(f"{self.BATTLE_HAND_CARD_MIN_COST_PREFIX}{min_cost}")

    def _magic_source_clauses(self, source: CardInstance) -> list[Any]:
        clauses: list[Any] = [
            effect for effect in source.card.effects if effect.timing is EffectTiming.ON_CAST_MAGIC
        ]
        clauses.extend(trigger for trigger in source.card.triggers if trigger.when is TriggerTiming.ON_PLAY)
        return clauses

    def _magic_activation_count(self, player: Player, source: CardInstance) -> int:
        if self.BATTLE_DOUBLE_MAGIC_FLAG in player.flags and source.card.type is CardType.MAGIC:
            return 2
        return 1

    def _begin_magic_cast(self, source: CardInstance, ctx: Context) -> MagicCastFrame:
        if source.iid in self._magic_cast_frames or source in source.owner.resolving:
            raise RuntimeError(f"Magic {source.iid} already resolving")
        if self._is_blue_arcana_magic(source):
            source.owner.flags.discard("turn:pc04_next_blue_arcana_magic_zero_cost")
        clauses = self._magic_source_clauses(source)
        remaining_activations = self._magic_activation_count(source.owner, source) if clauses else 1
        frame = MagicCastFrame(source, ctx, clauses, remaining_activations=remaining_activations)
        self._magic_cast_frames[source.iid] = frame
        source.area = AreaType.RESOLVING
        source.owner.resolving.append(source)
        self._record_zone_move(source, AreaType.HAND, AreaType.RESOLVING, cause="cast_start")
        return frame

    def _finish_magic_cast_if_ready(self, frame: MagicCastFrame) -> None:
        if frame.dispatching or frame.running_callbacks or frame.pending_clauses:
            return
        source = frame.source
        if self._magic_cast_frames.get(source.iid) is not frame:
            return
        resolving = source.area is AreaType.RESOLVING and source in source.owner.resolving
        banished = source.area is AreaType.REMOVED and source in source.owner.removed
        if not resolving and not banished:
            raise RuntimeError(f"Magic {source.iid} left resolving before source completion")
        if frame.remaining_activations > 1 and not self._terminal_game_over and resolving:
            next_clauses = self._magic_source_clauses(source)
            frame.remaining_activations -= 1
            if next_clauses:
                frame.context = Context(controller=frame.context.controller, source=source)
                frame.pending_clauses = next_clauses
                frame.continuation_queued = False
                frame.dispatching = True
                try:
                    self._resolve_magic_source(frame)
                finally:
                    frame.dispatching = False
                self._finish_magic_cast_if_ready(frame)
                return
        if not frame.listeners_collected and not self._terminal_game_over:
            # Conditions observe the completed source effects for synchronous,
            # interactive and manually split casts at the same logical instant.
            frame.listeners_collected = True
            self.triggers.emit(EffectTiming.ON_CAST_MAGIC, frame.context, exclude_instance=source)
            self.triggers.emit(TriggerTiming.ON_PLAY, frame.context, exclude_instance=source)
            self.triggers.emit(EffectTiming.ON_CARD_USED, frame.context)
        if resolving:
            source.owner.resolving.remove(source)
            if frame.return_to_hand_on_completion:
                self.add_to_hand(source.owner, source, from_area=AreaType.RESOLVING, record_event=False)
            else:
                source.area = AreaType.TRASH
                source.owner.trash.append(source)
        del self._magic_cast_frames[source.iid]
        if resolving:
            self._record_zone_move(source, AreaType.RESOLVING, source.area, cause="cast_complete")

    def return_cast_to_hand_on_completion(self, source: CardInstance) -> None:
        frame = self._magic_cast_frames.get(source.iid)
        if frame is None or frame.source is not source or source.area is not AreaType.RESOLVING:
            raise IllegalActionError("Magic is not resolving")
        frame.return_to_hand_on_completion = True

    def banish_resolving_magic(self, source: CardInstance) -> None:
        if (source.iid not in self._magic_cast_frames or source.area is not AreaType.RESOLVING
                or source not in source.owner.resolving):
            raise IllegalActionError("Magic is not resolving")
        source.owner.resolving.remove(source)
        source.area = AreaType.REMOVED
        source.owner.removed.append(source)
        self._record_zone_move(source, AreaType.RESOLVING, AreaType.REMOVED, cause="effect")

    def complete_magic_source_effect(self, source: CardInstance, effect: Any, ctx: Context | None = None) -> None:
        """Complete a callback, skipped clause, or Session-owned split clause."""
        frame = self._magic_cast_frames.get(source.iid)
        if frame is None:
            return
        for index, clause in enumerate(frame.pending_clauses):
            if clause is effect:
                del frame.pending_clauses[index]
                break
        self._finish_magic_cast_if_ready(frame)

    def prepare_manual_magic_effect(self, source: CardInstance, effect: Any, ctx: Context) -> None:
        """Hold the current split clause and enqueue all later source clauses."""
        frame = self._magic_cast_frames.get(source.iid)
        if frame is None or frame.continuation_queued:
            raise RuntimeError(f"Magic {source.iid} has no unclaimed manual continuation")
        if not frame.pending_clauses or frame.pending_clauses[0] is not effect:
            raise RuntimeError(f"manual Magic clause is not the first pending clause: {source.iid}")
        frame.context = ctx
        self.triggers.enqueue_magic_source_clauses(source, ctx, frame.pending_clauses[1:])
        frame.continuation_queued = True

    def _resolve_magic_source(self, frame: MagicCastFrame) -> None:
        source, ctx = frame.source, frame.context
        for clause in list(frame.pending_clauses):
            if (isinstance(clause, EffectSpec) and effect_once_per_turn_used(clause, source)
                    or clause.condition and not clause.condition(source, self.state, ctx)):
                self.complete_magic_source_effect(source, clause, ctx)
                continue
            if isinstance(clause, EffectSpec) and self.defer_source_effect_choice is not None:
                with self.effect_target_context(source, clause, ctx):
                    choice_result = self.defer_source_effect_choice(source, clause, ctx)
                if choice_result is None or choice_result:
                    # None means another source currently owns the prompt;
                    # this clause has not been offered or executed yet.
                    continuation = frame.pending_clauses if choice_result is None else frame.pending_clauses[1:]
                    self.triggers.enqueue_magic_source_clauses(source, ctx, continuation,
                                                              after_pending=choice_result is None)
                    frame.continuation_queued = True
                    return
            self._record_effect_event(source, clause, ctx)
            if isinstance(clause, EffectSpec):
                self._run_pre_target_effect(clause, source, ctx)
            self._run_effect_callback(clause.fn, source, self.state, ctx, effect=clause)

    def finish_magic_casts_on_game_over(self) -> None:
        """No more choices resolve after a terminal game result."""
        self._terminal_game_over = True
        for frame in list(self._magic_cast_frames.values()):
            self.triggers.discard_pending(instance=frame.source)
            frame.pending_clauses.clear()
            frame.dispatching = False
            frame.running_callbacks = 0
            self._finish_magic_cast_if_ready(frame)

    def _run_pre_target_effect(self, effect: Any, source: CardInstance, ctx: Context) -> None:
        pre_target_fn = getattr(effect, "pre_target_fn", None)
        applied = getattr(ctx, "_pre_target_effects_applied", [])
        if pre_target_fn is None or any(previous is effect for previous in applied):
            return
        try:
            pre_target_fn(source, self.state, ctx)
        except GameOver:
            self.finish_magic_casts_on_game_over()
            raise
        applied.append(effect)
        setattr(ctx, "_pre_target_effects_applied", applied)

    def _flush_pending_destroy_events(self) -> None:
        if self._terminal_game_over or self._flushing_destroy_events:
            return
        self._flushing_destroy_events = True
        try:
            while self._pending_destroy_events:
                pending = list(self._pending_destroy_events)
                self._pending_destroy_events.clear()
                destroyed_group = tuple(ci for ci, _ in pending)
                claims: set[str] = set()
                for ci, ctx in pending:
                    ctx.destroyed_group = destroyed_group
                    ctx.destroyed_group_claims = claims
                    self._resolve_destroy_event(ci, ctx)
        finally:
            self._flushing_destroy_events = False

    def set_policies(self, p1_policy, p2_policy) -> None:
        self._policies = [p1_policy, p2_policy]

    def policy_for(self, player: Player):
        return self._policies[self.state.players.index(player)]

    # ---- basic verbs --------------------------------------------------

    def _record_visual_event(self, event: dict[str, Any]) -> None:
        self.visual_events.append(event)

    def record_status_applied(self, target: CardInstance | ForceInstance, polarity: StatusPolarity) -> None:
        """Freeze the target's position identity immediately after a status takes effect."""
        subject: dict[str, Any] = {"side": target.owner.side.name}
        if isinstance(target, ForceInstance):
            if target.destroyed or target not in target.owner.forces:
                return
            subject["forceId"] = target.force.id
        else:
            area = target.area
            if area not in (AreaType.FIELD, AreaType.BASE, AreaType.HAND) or target not in getattr(target.owner, area.value):
                return
            subject.update(cardIid=target.iid, area=area.value)
        contract = getattr(self, "_effect_target_contract", None)
        effect = contract[1] if contract is not None else None
        subject["polarity"] = (effect.polarity if effect is not None else None) or polarity
        if effect is not None:
            if effect.apply_vfx:
                subject["applyVfx"] = effect.apply_vfx
        self._record_visual_event({"type": "status_applied", "targets": [subject]})

    _SILENT_STATUS_FLAGS = frozenset({
        "must_be_blocked",
        "unblockable_by_cost_at_most_3",
    })
    _SILENT_STATUS_FLAG_PREFIXES = (
        "battle:",
        "opponent_effect_target_protection:",
    )

    @classmethod
    def _is_silent_status_flag(cls, flag: str) -> bool:
        return flag in cls._SILENT_STATUS_FLAGS or flag.startswith(cls._SILENT_STATUS_FLAG_PREFIXES)

    def apply_status_flag(
            self,
            target: CardInstance | ForceInstance,
            flag: str,
            polarity: StatusPolarity,
            *,
            record_visual: bool = True,
    ) -> None:
        if flag not in target.flags:
            target.flags.add(flag)
            if record_visual and not self._is_silent_status_flag(flag):
                self.record_status_applied(target, polarity)

    def _visual_source_card(self, source) -> dict[str, Any] | None:
        """Freeze public attribution before zone cleanup changes the source."""
        if not isinstance(source, CardInstance):
            return None
        identity = {"ownerSide": source.owner.side.name, "area": source.area.value}
        if source.area in {AreaType.HAND, AreaType.DECK}:
            return {**identity, "faceDown": True}
        return {**identity, "iid": source.iid, "cardId": source.card.id,
                "manaColor": self._mana_color_of(source).name, "faceDown": False}

    def _record_phase_visual_event(self, phase: str, player: Player) -> None:
        self._record_visual_event({
            "type": "phase",
            "phase": phase,
            "side": player.side.name,
        })

    def _record_zone_move(self, ci: CardInstance, from_area: AreaType, to_area: AreaType,
                          *, cause: str | None = None) -> None:
        if from_area is to_area:
            return
        event = {
            "card": ci,
            "from": from_area,
            "to": to_area,
        }
        if cause is not None:
            event["cause"] = cause
        if from_area is AreaType.DECK and to_area is AreaType.HAND:
            reveal_reason = next(
                (reason for _player, revealed_ci, reason in reversed(self.public_reveals) if revealed_ci is ci),
                None,
            )
            if reveal_reason is not None:
                event["revealed"] = True
                event["revealReason"] = reveal_reason
        self.zone_move_events.append(event)
        self._record_visual_event({"type": "zone_move", **event})

    def add_to_hand(
            self,
            player: Player,
            ci: CardInstance,
            *,
            from_area: AreaType | None = None,
            record_event: bool = True,
    ) -> bool:
        source_area = from_area or ci.area
        if (source_area is AreaType.TRASH and ci in player.trash
                and (ci.card.id == "purple_04_02_01_00" or any(
                    effect.params.get("return_from_trash_enters_field") for effect in ci.card.effects))):
            self.summon_from_trash(player, ci)
            return True
        if source_area is AreaType.TRASH and ci in player.trash:
            player.trash.remove(ci)
        if not self.ignore_hand_cap and len(player.hand) >= HAND_CAP:
            ci.area = AreaType.TRASH
            player.trash.append(ci)
            if record_event:
                self._record_zone_move(ci, source_area, AreaType.TRASH)
            return False
        ci.area = AreaType.HAND
        player.hand.append(ci)
        if record_event:
            self._record_zone_move(ci, source_area, AreaType.HAND)
        if source_area is AreaType.TRASH:
            contract = getattr(self, "_effect_target_contract", None)
            source = contract[0] if contract is not None else None
            self.triggers.emit(EffectTiming.ON_RETURN_TO_HAND,
                               Context(controller=source.owner if source is not None else player,
                                       source=source, target=ci))
            self._resolve_triggers_if_idle()
        return True

    def outside_card_choices(self, effect) -> list:
        """Resolve a declared, ordered list of outside-game card names."""
        from zz.cards import CARD_REGISTRY

        ids = effect.params.get("outside_card_ids") if effect is not None else None
        if not isinstance(ids, (list, tuple)) or not ids or len(set(ids)) != len(ids):
            raise ValueError("outside-card selection requires distinct card IDs")
        return [CARD_REGISTRY[card_id] for card_id in ids]

    def pc03_current_card_id(self, owner: Player, card_id: str) -> str:
        """Resolve the owner's current face for any previously upgraded card."""
        if owner not in self.state.players:
            raise IllegalActionError("PC03 card owner is not in this game")
        seen = set()
        while card_id in owner.pc03_upgrades:
            if card_id in seen:
                raise RuntimeError("cycle in PC03 evolution mapping")
            seen.add(card_id)
            card_id = owner.pc03_upgrades[card_id]
        return card_id

    def add_card_from_outside_to_hand(self, owner: Player, card_id: str) -> CardInstance:
        from zz.cards import CARD_REGISTRY

        card_id = self.pc03_current_card_id(owner, card_id)
        card = CARD_REGISTRY[card_id]
        ci = CardInstance(card=card, owner=owner, iid=self.state.allocate_iid(), area=AreaType.OUTSIDE)
        self.add_to_hand(owner, ci, from_area=AreaType.OUTSIDE)
        return ci

    def add_card_from_outside_to_base(self, owner: Player, card_id: str, *, source: CardInstance,
                                      rested: bool = False) -> CardInstance:
        if owner not in self.state.players or not isinstance(source, CardInstance):
            raise IllegalActionError("outside Base placement requires an owner and card effect source")
        from zz.cards import CARD_REGISTRY

        replacement = self.select_target(owner, "ally_base", 1, 1) if len(owner.base) >= BASE_CAP else []
        self._make_base_space(owner, replacement[0].iid if replacement else None)
        ci = CardInstance(CARD_REGISTRY[self.pc03_current_card_id(owner, card_id)], owner,
                          iid=self.state.allocate_iid(), area=AreaType.BASE, rested=rested)
        owner.base.append(ci)
        self._record_zone_move(ci, AreaType.OUTSIDE, AreaType.BASE)
        self._record_mana_placement(ci)
        return ci

    def can_pc03_evolve(self, player: Player, family_id: str) -> bool:
        if not isinstance(family_id, str) or not family_id:
            raise ValueError("PC03 evolution requires a family id")
        return (player in self.state.players and self.state.active is player
                and player.pc03_evolution_turns.get(family_id) != self.state.turn)

    def pc03_evolution_trigger_eligible(self, source: CardInstance, effect: Any, ctx: Context) -> bool:
        params = getattr(effect, "params", {})
        if "pc03_evolution_pairs" not in params:
            return True
        family = params.get("pc03_evolution_family")
        race = params.get("pc03_evolution_race")
        if not family or not race:
            raise ValueError(f"PC03 evolution metadata missing for {source.card.id}")
        summoned = ctx.source
        return bool(source.area is AreaType.FIELD and source in source.owner.field
                    and ctx.controller is source.owner and self.can_pc03_evolve(source.owner, family)
                    and isinstance(summoned, CardInstance) and summoned.owner is source.owner
                    and summoned.card.type is CardType.F_MINION
                    and race in summoned.card.race_jp.split("|")
                    and ctx.summon_source_area is AreaType.HAND)

    def apply_pc03_evolution(self, *, source: CardInstance, context: Context,
                             upgrades: Iterable[tuple[str, str]], family_id: str | None = None) -> bool:
        from zz.cards import CARD_REGISTRY
        from zz.pc03 import expand_pc03_evolution_pairs

        owner = source.owner
        if family_id is not None and not self.can_pc03_evolve(owner, family_id):
            return False
        pairs = dict(upgrades)
        if not pairs:
            raise ValueError("PC03 evolution requires upgrade pairs")
        # Validate the whole operation before changing any face or allowance.
        for old, new in pairs.items():
            if old not in CARD_REGISTRY or new not in CARD_REGISTRY:
                raise ValueError(f"unknown PC03 evolution pair {old} -> {new}")
        targets = {old: self.pc03_current_card_id(owner, new) for old, new in pairs.items()}
        for old, target in targets.items():
            if target not in CARD_REGISTRY:
                raise ValueError(f"unknown PC03 evolution target for {old}: {target}")
        pairs = expand_pc03_evolution_pairs(targets)
        regions = (owner.deck, owner.hand, owner.base, owner.field, owner.trash,
                   owner.resolving, owner.removed)
        instances = []
        seen = set()
        def visit(ci: CardInstance) -> None:
            if id(ci) in seen:
                return
            seen.add(id(ci))
            if ci.owner is owner and ci.card.id in pairs:
                instances.append((ci, CARD_REGISTRY[pairs[ci.card.id]]))
            for blessing in ci.blessings:
                visit(blessing)
        for region in regions:
            for ci in region:
                visit(ci)
        for _host, blessing in self.pending_blessing_returns:
            visit(blessing)
        public_changes = []
        for ci, new_card in instances:
            before = copy(ci) if ci.area in (AreaType.FIELD, AreaType.BASE) else None
            ci.card = new_card
            if before is not None:
                public_changes.append({"before": before, "after": copy(ci), "area": ci.area.value})
        owner.pc03_upgrades.update(pairs)
        if family_id is not None:
            owner.pc03_evolution_turns[family_id] = self.state.turn
        if public_changes:
            self._record_visual_event({"type": "evolution", "side": owner.side.name, "cards": public_changes})
        return True

    def draw(
            self,
            player: Player,
            n: int = 1,
            *,
            deck_out_loses: bool = False,
            record_event: bool = True,
    ) -> list[CardInstance]:
        drawn = []
        for _ in range(n):
            if not player.deck:
                if deck_out_loses:
                    winner = self.state.players[1 - self.state.players.index(player)]
                    raise GameOver(winner=winner, reason=f"{player.name} decked out")
                break
            ci = player.deck.pop(0)
            self.add_to_hand(player, ci, from_area=AreaType.DECK, record_event=record_event)
            drawn.append(ci)
        return drawn

    def heal(self, target_player: Player, amount: int) -> None:
        if id(target_player) in self._player_healing_blocked:
            return
        before = target_player.life
        target_player.life = min(target_player.life + amount, LIFE_CAP)
        healed = target_player.life - before
        if healed > 0:
            self._record_visual_event({
                "type": "heal",
                "targetKind": "player",
                "side": target_player.side.name,
                "amount": healed,
            })

    def heal_target(self, target, amount: int) -> None:
        if isinstance(target, Player):
            self.heal(target, amount)
        elif isinstance(target, ForceInstance):
            if id(target) in self._force_healing_blocked:
                return
            before = target.life
            target.life = min(target.life + amount, LIFE_CAP)
            healed = target.life - before
            if healed > 0:
                self._record_visual_event({
                    "type": "heal",
                    "targetKind": "force",
                    "side": target.owner.side.name,
                    "forceId": target.force.id,
                    "amount": healed,
                })

    def refresh_target(self, target) -> bool:
        if self._minion_activation_locked(target) or (
            isinstance(target, CardInstance) and self._action_restricted(target, "refresh")
        ):
            return False
        if not getattr(target, "rested", False):
            return False
        target.rested = False
        if isinstance(target, ForceInstance):
            self._record_visual_event({
                "type": "refresh",
                "targetKind": "force",
                "side": target.owner.side.name,
                "forceId": target.force.id,
            })
            return True
        owner = getattr(target, "owner", None)
        if owner is None:
            return True
        self._record_visual_event({
            "type": "refresh",
            "targetKind": "card",
            "side": owner.side.name,
            "card": target,
        })
        if (
            target.area is AreaType.FIELD
            and target in owner.field
            and target.card.type in (CardType.F_MINION, CardType.B_MINION)
        ):
            target_races = set((target.card.race_jp or "").split("|"))
            for grant in list(self._turn_refresh_minion_buffs):
                if grant["owner"] is owner and target_races.intersection(grant["races"]):
                    self.modify_stat(
                        target,
                        bp_delta=grant["bp_delta"],
                        dp_delta=grant["dp_delta"],
                        duration="permanent",
                    )
        return True

    def activate_all_minions_and_mana(self, owner: Player, *, source: CardInstance) -> None:
        if owner not in self.state.players or not isinstance(source, CardInstance):
            raise IllegalActionError("activation requires a player and card effect source")
        for target in list(owner.field) + list(owner.base):
            self.refresh_target(target)

    def grant_destroy_return_to_hand(self, target: CardInstance, *, source: CardInstance) -> None:
        if target.area is not AreaType.FIELD or target not in target.owner.field or not isinstance(source, CardInstance):
            raise IllegalActionError("destruction return grant requires a Field Minion and card effect source")
        self.apply_status_flag(target, "pc04:destroy_return_to_hand", "buff")

    def apply_temporary_action_restriction(self, target: CardInstance, *, blocked_actions: Iterable[str],
                                           expires_after_turn_owner: Player, expires_after_owner_turns: int) -> None:
        actions = tuple(blocked_actions)
        if (target.area is not AreaType.FIELD or target not in target.owner.field
                or expires_after_turn_owner not in self.state.players or expires_after_owner_turns < 1
                or not actions or any(action not in {"attack", "block", "move"} for action in actions)):
            raise IllegalActionError("invalid temporary action restriction")
        self._action_lock_serial += 1
        markers = {f"pc04:action_lock:{action}:{self._action_lock_serial}" for action in actions}
        target.flags.update(markers)
        remaining = expires_after_owner_turns + int(self.state.active is expires_after_turn_owner)

        def expire() -> None:
            nonlocal remaining
            remaining -= 1
            if remaining:
                self.schedule_turn_end_effect(expires_after_turn_owner, expire)
            else:
                target.flags.difference_update(markers)

        self.schedule_turn_end_effect(expires_after_turn_owner, expire)
        self.record_status_applied(target, "debuff")

    def apply_pc03_temporary_attack_grant(self, *, source, context, target_color, target_types, effect, duration):
        if duration != "turn" or effect.timing is not EffectTiming.ON_ATTACK:
            raise ValueError("invalid PC03 attack grant")
        self._pc03_attack_grants.append({"owner": source.owner, "color": target_color,
                                         "types": tuple(target_types), "effect": effect})

    def _effect_modified_bp_delta(self, bp_delta: int) -> int:
        contract = getattr(self, "_effect_target_contract", None)
        if bp_delta < 0 and contract is not None:
            controller = contract[0].owner
            bp_delta += sum(getattr(permanent.card, "effect_bp_delta_modifier", 0)
                            for permanent in controller.field if permanent.area is AreaType.FIELD)
        return bp_delta

    def modify_stat(
            self,
            ci: CardInstance,
            bp_delta: int = 0,
            dp_delta: int = 0,
            *,
            dp_set: int | None = None,
            duration: str = "turn",
            applying_status: bool = True,
    ) -> None:
        bp_delta = self._effect_modified_bp_delta(bp_delta)
        if duration not in {"turn", "battle", "permanent"}:
            raise ValueError(f"unsupported stat modifier duration: {duration!r}")
        if dp_set is not None:
            if isinstance(dp_set, bool) or not isinstance(dp_set, int) or dp_set < 0:
                raise ValueError(f"dp_set must be a non-negative integer, got {dp_set!r}")
            if dp_delta:
                raise ValueError("dp_set cannot be combined with dp_delta")
            dp_delta = dp_set - self.effective_dp(ci)
        if duration == "permanent":
            ci.permanent_bp_mod += bp_delta
            ci.permanent_dp_mod += dp_delta
        elif duration == "battle":
            ci.battle_bp_mod += bp_delta
            ci.battle_dp_mod += dp_delta
        else:
            ci.bp_mod += bp_delta
            ci.dp_mod += dp_delta
        if applying_status and (bp_delta or dp_delta):
            self.record_status_applied(ci, "debuff" if min(bp_delta, dp_delta) < 0 else "buff")
        if self._effect_resolution_depth == 0:
            self._resolve_state_based_actions()

    def add_turn_stat_modifier(
            self,
            controller: Player,
            *,
            target_kind: str,
            bp_delta: int = 0,
            dp_delta: int = 0,
            max_cost: int | None = None,
            min_cost: int | None = None,
            max_bp: int | None = None,
            max_dp: int | None = None,
            color: Color | str | None = None,
            source: CardInstance | None = None,
    ) -> None:
        try:
            controller_idx = self.state.players.index(controller)
        except ValueError:
            return
        bp_delta = self._effect_modified_bp_delta(bp_delta)
        modifier = {
            "controller_idx": controller_idx,
            "target_kind": target_kind,
            "bp_delta": bp_delta,
            "dp_delta": dp_delta,
            "max_cost": max_cost,
            "min_cost": min_cost,
            "max_bp": max_bp,
            "max_dp": max_dp,
            "color": self._color_value(color),
            "source_card_id": None if source is None else source.card.id,
            "source_name": "Turn stat modifier" if source is None else source.card.name_jp,
        }
        self._turn_stat_modifiers.append(modifier)
        if bp_delta or dp_delta:
            polarity = "debuff" if min(bp_delta, dp_delta) < 0 else "buff"
            for player in self.state.players:
                for target in player.field:
                    if self._turn_stat_modifier_matches(target, modifier):
                        self.record_status_applied(target, polarity)
        if self._effect_resolution_depth == 0:
            self._resolve_state_based_actions()

    def _restore_ex04_granted_card(self, ci: CardInstance) -> None:
        base = getattr(ci, "_ex04_granted_base_card", None)
        if base is not None:
            ci.card = base
        for name in ("_ex04_granted_base_card", "_ex04_granted_entries"):
            try:
                delattr(ci, name)
            except AttributeError:
                pass

    def _drop_ex04_turn_grant(self, ci: CardInstance) -> None:
        entries = [
            item for item in getattr(ci, "_ex04_granted_entries", ()) or ()
            if item[0] != "turn"
        ]
        ci._ex04_granted_entries = entries
        ci.flags.discard("turn:ex04_granted_card_overlay")
        from zz.ex04_cards._shard2_local import rebuild_granted_overlay

        rebuild_granted_overlay(ci)

    def _restore_ex04_turn_grants(self) -> None:
        for player in self.state.players:
            for zone in (player.field, player.base, player.hand, player.trash, player.removed):
                for ci in zone:
                    for instance in (ci, *ci.blessings):
                        if "turn:ex04_granted_card_overlay" in instance.flags:
                            self._drop_ex04_turn_grant(instance)

    def _reset_card_modifiers(self, ci: CardInstance) -> None:
        if ci.area is AreaType.FIELD and not any(card is ci for card in ci.owner.field):
            # All normal field exits clear modifiers after removing the card.
            # An unstarted summon remains invalid if that instance re-enters.
            self.triggers.invalidate_unstarted_summon(ci)
        self._restore_ex04_granted_card(ci)
        self._remove_granted_force_ability(ci)
        ci.bp_mod = 0
        ci.dp_mod = 0
        ci.permanent_bp_mod = 0
        ci.permanent_dp_mod = 0
        ci.battle_bp_mod = 0
        ci.battle_dp_mod = 0
        ci.extra_keywords = []
        ci.flags.clear()
        ci.mana_color_override = None

    def _reset_card_zone_state(self, ci: CardInstance) -> None:
        self._reset_card_modifiers(ci)
        ci.rested = False
        ci.summoning_sickness = True

    def add_keyword(self, ci: CardInstance, kw: Keyword, *, duration: str = "permanent") -> None:
        if duration not in {"turn", "permanent"}:
            raise ValueError(f"unsupported keyword duration: {duration!r}")
        marker = f"turn:keyword:{kw.name}"
        added = kw not in ci.extra_keywords
        extended = duration == "permanent" and marker in ci.flags
        if duration == "permanent":
            ci.flags.discard(marker)
        elif added:
            ci.flags.add(marker)
        if added:
            ci.extra_keywords.append(kw)
        if (added or extended) and kw not in ci.card.keywords:
            self.record_status_applied(ci, "debuff" if kw is Keyword.CANNOT_BLOCK else "buff")

    def apply_conditioned_keyword_aura(self, *, source, keyword, target_race, controller_turn_only, source_must_remain_active):
        # The continuous declaration is evaluated on demand by effective_keywords.
        if not any(e.params.get("conditional_keyword_aura") for e in source.card.effects):
            raise ValueError("missing conditional keyword aura declaration")

    def register_cost_change_immunity(self, *, source, **_options):
        # Cost immunity is evaluated from the in-play declaration on every payment.
        if not any(e.params.get("cost_change_immunity") for e in source.card.effects):
            raise ValueError("missing cost immunity declaration")

    def pc03_summon_effect_suppressed(self, source, timing):
        return (timing is EffectTiming.ON_SUMMON
                and source.card.type is CardType.F_MINION
                and self._card_color(source.card) is not Color.YELLOW
                and any(e.params.get("pc03_summon_suppression")
                        for player in self.state.players for permanent in player.field
                        if permanent.area is AreaType.FIELD
                        for e in permanent.card.effects))

    def is_summon_effect_suppressed(self, source: CardInstance, timing: EffectTiming, effect: Any = None) -> bool:
        if self.pc03_summon_effect_suppressed(source, timing):
            return True
        if timing is not EffectTiming.ON_SUMMON or source.card.type not in (CardType.F_MINION, CardType.B_MINION):
            return False
        if effect is not None:
            official_timing = getattr(effect, "official_timing", None)
            official_condition = getattr(effect, "official_condition", None) or ""
            if not _is_printed_summon_timing(official_timing):
                return False
            from zz.keyword_rules import cooperation_requirement

            if cooperation_requirement(official_condition) is not None:
                return False
        total_cost = sum(source.card.cost.values())
        for player in self.state.players:
            for permanent in player.field:
                if permanent.area is not AreaType.FIELD:
                    continue
                for continuous in permanent.card.effects:
                    if continuous.timing is not EffectTiming.CONTINUOUS:
                        continue
                    if continuous.active_areas is not None and permanent.area not in continuous.active_areas:
                        continue
                    max_cost = continuous.params.get("suppress_summon_effects_max_cost")
                    if max_cost is None or total_cost > int(max_cost):
                        continue
                    if continuous.condition is None or continuous.condition(
                        permanent,
                        self.state,
                        Context(controller=permanent.owner, source=permanent, target=source),
                    ):
                        return True
        return False

    def effective_keywords(self, ci: CardInstance) -> list[Keyword]:
        keywords = list(ci.keywords)
        if ci.area is AreaType.FIELD and ci.blessings:
            from zz.pc02 import blessing_keywords

            for keyword in blessing_keywords(ci):
                if keyword not in keywords:
                    keywords.append(keyword)
        if ci.area is AreaType.FIELD:
            for player in self.state.players:
                for source in player.field:
                    if source.area is not AreaType.FIELD:
                        continue
                    for effect in source.card.effects:
                        aura = effect.params.get("conditional_keyword_aura")
                        if (effect.timing is EffectTiming.CONTINUOUS and aura
                                and (effect.active_areas is None or source.area in effect.active_areas)
                                and source.owner is ci.owner
                                and (not aura.get("controller_turn_only") or self.state.active is source.owner)
                                and aura["race"] in ci.card.race_jp.split("|")):
                            keyword = Keyword[aura["keyword"].upper()]
                            if keyword not in keywords:
                                keywords.append(keyword)
                    keyword_aura = source.card.keyword_aura
                    if keyword_aura is None:
                        continue
                    for keyword in keyword_aura(source, ci, self.state):
                        if keyword not in keywords:
                            keywords.append(keyword)
        return keywords

    def has_keyword(self, ci: CardInstance, kw: Keyword) -> bool:
        return kw in self.effective_keywords(ci)

    def _force_for_passive(self, fn: Callable) -> ForceInstance | None:
        force_iid = getattr(fn, "_force_iid", None)
        if force_iid is None:
            return None
        for player in self.state.players:
            for force in player.forces:
                if id(force) == force_iid:
                    return force
        return None

    def card_active_effects(self, ci: CardInstance) -> list[dict[str, Any]]:
        effects: list[dict[str, Any]] = []
        if ci.bp_mod or ci.dp_mod:
            effects.append({
                "kind": "turn_stat_modifier",
                "sourceName": "Turn stat modifier",
                "bpDelta": ci.bp_mod,
                "dpDelta": ci.dp_mod,
            })
        if ci.battle_bp_mod or ci.battle_dp_mod:
            effects.append({
                "kind": "battle_stat_modifier",
                "bpDelta": ci.battle_bp_mod,
                "dpDelta": ci.battle_dp_mod,
            })
        if ci.permanent_bp_mod or ci.permanent_dp_mod:
            effects.append({
                "kind": "permanent_stat_modifier",
                "sourceName": "Permanent stat modifier",
                "bpDelta": ci.permanent_bp_mod,
                "dpDelta": ci.permanent_dp_mod,
            })
        if ci.extra_keywords:
            effects.append({
                "kind": "keyword_modifier",
                "sourceName": "Keyword modifier",
                "keywords": [kw.name for kw in ci.extra_keywords],
            })
        visible_flags = {
            "cannot_move": ("cannot_move", "Cannot move"),
            "pc02r:cannot_attack": ("cannot_attack", "Cannot attack"),
            "pc02r:cannot_attack_player": ("cannot_attack_player", "Cannot attack the player"),
            "pc02r:cannot_attack_life:granted": ("cannot_attack_player", "Cannot attack the player"),
            "pc01r:locked_until_owner_turn_end": ("action_lock", "Attack, block, and movement lock"),
            "turn:pc01r_opponent_magic_immune": ("magic_selection_immunity", "Opponent Magic selection immunity"),
            "turn:pc01r_always_wins_battle": ("battle_auto_win", "Wins battle regardless of BP"),
            "turn:pc02_always_wins_battle": ("battle_auto_win", "Wins battle regardless of BP"),
            "turn:pc02_cannot_attack": ("cannot_attack", "Cannot attack this turn"),
            "turn:must_block": ("must_block", "Must block this turn"),
            "must_be_blocked": ("must_be_blocked", "Must be blocked when attacking"),
            "unblockable_by_cost_at_most_3": ("unblockable_by_cost_at_most_3", "Cannot be blocked by cost 3 or less"),
        }
        for flag, (kind, source_name) in visible_flags.items():
            if flag in ci.flags:
                effects.append({"kind": kind, "sourceName": source_name})
        locked_actions = sorted({flag.split(":")[2] for flag in ci.flags
                                 if flag.startswith("pc04:action_lock:")})
        if locked_actions:
            effects.append({"kind": "action_lock", "actions": locked_actions,
                            "sourceName": "Action restriction"})
        if self._opponent_effect_target_protected(ci):
            effects.append({"kind": "turn_effect_selection_immunity"})
        if any(flag.startswith(("force_block_iid:", "battle:force_block_iid:")) for flag in ci.flags):
            effects.append({"kind": "forced_blocker"})
        if ci.area is AreaType.FIELD and ci.card.cannot_move_on_own_turn and self.state.active is ci.owner:
            effects.append({"kind": "cannot_move", "sourceName": "Cannot move during own turn"})
        if (
            ci.area is AreaType.FIELD
            and ci.card.type in (CardType.F_MINION, CardType.B_MINION)
            and self._card_color(ci.card) is not Color.COLORLESS
            and self.TURN_COLORED_MINIONS_CANNOT_ATTACK_OR_BLOCK_FLAG in ci.owner.flags
        ):
            effects.append({"kind": "cannot_attack_and_block", "sourceName": "Cannot attack or block this turn"})
        if self._skip_refresh_flag(ci.owner.side) in ci.flags:
            effects.append({"kind": "skip_next_refresh"})
        aura_source = self._opponent_refresh_lock_source(ci)
        if self._standby_activation_lock_flag(ci.owner) in ci.flags:
            effects.append({
                "kind": "cannot_activate",
                "sourceName": "Cannot activate until the end of your next Standby Phase",
                "duration": "until_next_owner_standby_end",
            })
        elif aura_source is not None:
            effects.append({
                "kind": "cannot_activate_aura",
                "sourceType": "card",
                "sourceCardId": aura_source.card.id,
                "sourceCardIid": aura_source.iid,
                "sourceName": aura_source.card.name_jp,
            })
        elif (ci.area is AreaType.FIELD
              and ci.card.type in (CardType.F_MINION, CardType.B_MINION)
              and self._minion_activation_locked(ci)):
            effects.append({
                "kind": "cannot_activate",
                "sourceName": "Cannot become active",
            })
        effects.extend(self._stat_bonus_effects(ci))
        if ci.area is not AreaType.FIELD:
            return effects
        from zz.pc02 import blessing_keywords

        base_keywords = list(ci.card.keywords)
        granted_keywords = [kw for kw in blessing_keywords(ci) if kw not in base_keywords and kw not in ci.extra_keywords]
        if granted_keywords:
            effects.append({"kind": "blessing_keywords", "keywords": [kw.name for kw in granted_keywords]})
            base_keywords.extend(granted_keywords)
        for player in self.state.players:
            for source in player.field:
                if source.area is not AreaType.FIELD:
                    continue
                if source.card.keyword_aura is None:
                    continue
                keywords = [
                    kw
                    for kw in source.card.keyword_aura(source, ci, self.state)
                    if kw not in base_keywords and kw not in ci.extra_keywords
                ]
                if keywords:
                    effects.append({
                        "kind": "keyword_aura",
                        "sourceType": "card",
                        "sourceCardId": source.card.id,
                        "sourceCardIid": source.iid,
                        "sourceName": source.card.name_jp,
                        "keywords": [kw.name for kw in keywords],
                    })
                    base_keywords.extend(keywords)
        return effects

    def reveal_card(self, player: Player, ci: CardInstance, reason: str) -> None:
        self.public_reveals.append((player, ci, reason))

    def reveal_top_cards(
            self,
            player: Player,
            cards: Iterable[CardInstance],
            *,
            reason: str | None = None,
            window_size: int | None = None,
    ) -> None:
        """Publish one complete opponent-visible top-deck open window."""
        window = list(cards)
        if reason is None:
            reason = "top_four" if (window_size or len(window)) == 4 else "top_cards"
        for card in window:
            self.reveal_card(player, card, reason)

    def _record_effect_event(self, ci: CardInstance, effect: Any, ctx: Context | None = None) -> None:
        announced = getattr(ctx, "_announced_effect_events", set())
        key = (ci.iid, id(effect))
        if key in announced:
            announced.remove(key)
            return
        timing = getattr(effect, "timing", getattr(effect, "when", None))
        if timing is EffectTiming.CONTINUOUS:
            return
        group = effect.params.get("announcement_group") if isinstance(effect, EffectSpec) else None
        if group and ctx is not None:
            # A printed ability can span multiple callbacks and player choices.
            displayed = getattr(ctx, "_displayed_effect_groups", None)
            if displayed is None:
                displayed = ctx._displayed_effect_groups = set()
            group_key = (ci.iid, timing, group)
            if group_key in displayed:
                return
            displayed.add(group_key)
        event = (ci, effect, ctx)
        self.effect_events.append(event)
        self._record_visual_event({
            "type": "effect",
            "card": ci,
            "effect": effect,
            "ctx": ctx,
        })

    def _announce_effect_event(self, ci: CardInstance, effect: Any, ctx: Context) -> None:
        """Disclose one pending clause before its pre-target work or private look."""
        announced = getattr(ctx, "_announced_effect_events", None)
        if announced is None:
            announced = set()
            setattr(ctx, "_announced_effect_events", announced)
        key = (ci.iid, id(effect))
        if key not in announced:
            self._record_effect_event(ci, effect, ctx)
            announced.add(key)

    def _cancel_effect_announcement(self, ci: CardInstance, effect: Any, ctx: Context) -> None:
        getattr(ctx, "_announced_effect_events", set()).discard((ci.iid, id(effect)))

    def prevent_player_damage(self, player: Player, amount: int) -> None:
        key = id(player)
        self._player_damage_reduction[key] = max(self._player_damage_reduction.get(key, 0), amount)

    def prevent_force_damage(self, player: Player, amount: int) -> None:
        for force in player.forces:
            key = id(force)
            self._force_damage_reduction[key] = max(self._force_damage_reduction.get(key, 0), amount)

    def prevent_force_damage_until_turn_end(
            self,
            player: Player,
            amount: int,
            *,
            end_player: Player | None = None,
            source: CardInstance | None = None,
    ) -> None:
        if amount < 0:
            raise ValueError("Force damage reduction cannot be negative")
        if player not in self.state.players:
            raise ValueError("Force damage reduction target must belong to this game")
        expiry_player = end_player or self.state.active
        if expiry_player not in self.state.players:
            raise ValueError("Force damage reduction expiry player must belong to this game")
        self._scheduled_force_damage_reductions.append({
            "player_side": player.side.name,
            "end_player_side": expiry_player.side.name,
            "amount": amount,
            "source_card_id": None if source is None else source.card.id,
            "source_card_iid": None if source is None else source.iid,
            "source_name": "Force damage prevention" if source is None else source.card.name_jp,
        })

    def prevent_next_player_life_damage(self, player: Player) -> None:
        if player not in self.state.players:
            raise ValueError("Life damage prevention target must belong to this game")
        self._next_player_life_damage_prevention.add(player.side.name)

    def add_turn_target_restriction(
            self,
            player: Player,
            *,
            life_recovery_allowed: bool = True,
            damage_reduction_allowed: bool = True,
            source: CardInstance | None = None,
    ) -> None:
        if player not in self.state.players:
            raise ValueError("turn restriction target must belong to this game")
        if not isinstance(life_recovery_allowed, bool) or not isinstance(damage_reduction_allowed, bool):
            raise TypeError("turn restriction values must be booleans")
        self._turn_target_restrictions.append({
            "player_side": player.side.name,
            "life_recovery_allowed": life_recovery_allowed,
            "damage_reduction_allowed": damage_reduction_allowed,
            "source_card_id": None if source is None else source.card.id,
            "source_card_iid": None if source is None else source.iid,
            "source_name": "Turn target restriction" if source is None else source.card.name_jp,
        })
        if not life_recovery_allowed:
            self._player_healing_blocked.add(id(player))
        if not damage_reduction_allowed:
            self._player_damage_reduction_blocked.add(id(player))
            self._force_damage_reduction_blocked.update(id(force) for force in player.forces)

    def turn_target_restrictions(self, player: Player) -> list[dict[str, Any]]:
        return [
            {
                "lifeRecoveryAllowed": restriction["life_recovery_allowed"],
                "damageReductionAllowed": restriction["damage_reduction_allowed"],
                "sourceCardId": restriction["source_card_id"],
                "sourceCardIid": restriction["source_card_iid"],
                "sourceName": restriction["source_name"],
            }
            for restriction in self._turn_target_restrictions
            if restriction["player_side"] == player.side.name
        ]

    def _yakutzork_player_damage_reduction(self, player: Player) -> int:
        if self.state.active is player:
            return 0
        return 1 if any(
            ci.card.id == "green_09_02_01_00" and ci.area is AreaType.FIELD
            for ci in player.field
        ) else 0

    def player_active_effects(self, player: Player) -> list[dict[str, Any]]:
        effects: list[dict[str, Any]] = []
        if id(player) in self._player_damage_reduction_blocked:
            effects.append({
                "kind": "damage_reduction_blocked",
                "target": "player",
                "sourceName": "Damage reduction blocked",
            })
        if player.side.name in self._next_player_life_damage_prevention:
            effects.append({
                "kind": "prevent_next_life_damage",
                "target": "player",
                "sourceName": "Next Life damage prevention",
                "amount": 1,
            })
        visible_flags = {
            "turn:pc01r_next_red_summon_rush": "next_red_minion_rush",
            "turn:pc01r_opponent_magic_plus3": "opponent_magic_cost_increase",
            "turn:pc01r_battle_win_damage": "battle_win_damage",
            "hunter_must_be_blocked": "hunter_must_be_blocked",
            "turn:pc02_return_damager": "return_enemy_damager",
            "turn:pc02_next_blue_magic_free": "next_blue_magic_free",
            "turn:pc02_draw_enemy_destroy": "draw_on_enemy_destroy",
            self.BATTLE_DOUBLE_MAGIC_FLAG: "double_magic_effects",
            self.TURN_COLORED_MINIONS_CANNOT_ATTACK_OR_BLOCK_FLAG: "colored_minions_cannot_attack_or_block",
            self.TURN_MAGIC_ONLY_YELLOW_FLAG: "magic_only_yellow",
            "turn:player_movement_locked": "player_movement_locked",
        }
        for flag, kind in visible_flags.items():
            if flag in player.flags:
                effects.append({"kind": kind, "target": "player"})
        for grant in self._turn_refresh_minion_buffs:
            if grant["owner"] is player:
                effects.append({
                    "kind": "golem_giant_refresh_buff",
                    "target": "player",
                    "sourceType": "card",
                    "sourceCardId": grant["source_card_id"],
                    "sourceCardIid": grant["source_card_iid"],
                    "sourceName": grant["source_name"],
                    "bpDelta": grant["bp_delta"],
                    "dpDelta": grant["dp_delta"],
                })
        for entry in self._scheduled_player_triggers:
            if entry["owner"] is player and entry["active"]:
                source = entry["source"]
                effects.append({
                    "kind": entry["kind"],
                    "target": "player",
                    "sourceType": "card",
                    "sourceCardId": source.card.id,
                    "sourceCardIid": source.iid,
                    "sourceName": source.card.name_jp,
                    "amount": entry["amount"],
                    "scope": "opponent_turn",
                })
        for flag in sorted(player.flags):
            if flag.startswith(self.BATTLE_HAND_CARD_MIN_COST_PREFIX):
                effects.append({
                    "kind": "battle_hand_card_min_cost_locked",
                    "target": "player",
                    "minOriginalCost": int(flag.removeprefix(self.BATTLE_HAND_CARD_MIN_COST_PREFIX)),
                })
        if id(player) in self._player_damage_reduction_blocked:
            return effects
        temporary = self._player_damage_reduction.get(id(player), 0)
        if temporary:
            effects.append({
                "kind": "prevent_player_damage",
                "target": "player",
                "sourceName": "Player damage prevention",
                "amount": temporary,
            })
        for source in player.field:
            if source.card.id != "green_09_02_01_00" or self.state.active is player:
                continue
            effects.append({
                "kind": "player_damage_reduction",
                "target": "player",
                "sourceType": "card",
                "sourceCardId": source.card.id,
                "sourceCardIid": source.iid,
                "sourceName": source.card.name_jp,
                "amount": 1,
                "scope": "opponent_turn",
            })
        for kind, fn in self._passive_modifiers:
            if kind != "player_dmg_reduce_from_minion":
                continue
            before = 99
            after = fn(before, "minion_dp", player, None)
            amount = max(0, before - after)
            if not amount:
                continue
            force = self._force_for_passive(fn)
            effects.append({
                "kind": "player_damage_reduction",
                "target": "player",
                "sourceType": "force",
                "sourceForceId": None if force is None else force.force.id,
                "sourceName": "Force passive" if force is None else force.force.name_jp,
                "amount": amount,
                "scope": "enemy_minion_dp",
            })
        for source in player.field:
            reducer = source.card.life_damage_reducer
            if reducer is None:
                continue
            probe = reducer(source, player, 99, None, "minion_dp", self.state)
            amount = max(0, 99 - probe)
            if amount:
                effects.append({
                    "kind": "player_damage_reduction",
                    "target": "player",
                    "sourceType": "card",
                    "sourceCardId": source.card.id,
                    "sourceCardIid": source.iid,
                    "sourceName": source.card.name_jp,
                    "amount": amount,
                    "scope": "card_source",
                })
        return effects

    def force_active_effects(self, force: ForceInstance) -> list[dict[str, Any]]:
        effects: list[dict[str, Any]] = []
        if self._skip_refresh_flag(force.owner.side) in getattr(force, "flags", set()):
            effects.append({"kind": "skip_next_refresh", "target": "force"})
        if id(force) in self._force_damage_reduction_blocked:
            effects.append({
                "kind": "damage_reduction_blocked",
                "target": "force",
                "sourceName": "Damage reduction blocked",
            })
            return effects
        amount = self._force_damage_reduction.get(id(force), 0)
        scheduled = [
            effect for effect in self._scheduled_force_damage_reductions
            if effect["player_side"] == force.owner.side.name
        ]
        amount = max(amount, *(int(effect["amount"]) for effect in scheduled)) if scheduled else amount
        if amount:
            effects.append({
                "kind": "prevent_force_damage",
                "target": "force",
                "sourceName": "Force damage prevention" if not scheduled else scheduled[-1]["source_name"],
                "amount": amount,
                **({
                    "sourceType": "card",
                    "sourceCardId": scheduled[-1]["source_card_id"],
                    "sourceCardIid": scheduled[-1]["source_card_iid"],
                } if scheduled else {}),
            })
        return effects

    def block_life_gain_and_damage_reduction(self, player: Player) -> None:
        self._player_damage_reduction_blocked.add(id(player))
        self._player_healing_blocked.add(id(player))
        for force in player.forces:
            self._force_damage_reduction_blocked.add(id(force))
            self._force_healing_blocked.add(id(force))

    def _resolve_state_based_actions(self) -> None:
        if self._resolving_state_based_actions:
            return
        self._resolving_state_based_actions = True
        try:
            while True:
                doomed = [
                    ci
                    for player in self.state.players
                    for ci in list(player.field)
                    if ci.area is AreaType.FIELD and self.effective_bp(ci) <= 0
                ]
                if not doomed:
                    break
                self._effect_resolution_depth += 1
                try:
                    for ci in doomed:
                        self._destroy(ci, source=None)
                finally:
                    self._effect_resolution_depth = max(0, self._effect_resolution_depth - 1)
                self._flush_pending_destroy_events()
                self.triggers.resolve_all()
        finally:
            self._resolving_state_based_actions = False

    # ---- phase machine ------------------------------------------------

    def _set_step(self, step: Step) -> None:
        self.state.step = step
        if step in (Step.START, Step.REFRESH, Step.DRAW):
            self.state.phase = Phase.STANDBY
        elif step is Step.MANA:
            self.state.phase = Phase.MANA
        elif step is Step.MAIN:
            self.state.phase = Phase.MAIN
        elif step is Step.END:
            self.state.phase = Phase.END
        # FLASH stays in MAIN phase (it's a sub-state)

    def begin_turn(self) -> None:
        """STANDBY (Start→Refresh→Draw) → MANA. Leaves engine at Step.MANA awaiting decision."""
        active = self.state.active
        # START
        self._set_step(Step.START)
        self._record_visual_event({
            "type": "turn_begin",
            "side": active.side.name,
            "turn": self.state.turn,
        })
        self.state.summoned_this_turn.clear()
        for player in self.state.players:
            player.flags = {
                flag for flag in player.flags
                if not flag.startswith(("turn:placed_mana:", "turn:placed_mana_race:"))
            }
        activation_lock = self._minion_activation_lock_flag(active)
        preserve_activation_lock = activation_lock in active.flags
        preserve_movement_lock = "pending_next_turn:movement_locked" in active.flags
        active.flags.clear()
        if preserve_activation_lock:
            active.flags.add(activation_lock)
        if preserve_movement_lock:
            active.flags.add("turn:player_movement_locked")
        for entry in self._scheduled_player_triggers:
            if entry["owner"] is not active and not entry["active"]:
                entry["active"] = True
        active.movement_right_count = 0
        active.movement_right_total = 0
        # Snapshot present-at-turn-start IIDs (for direct-player-attack gating)
        self.state.present_at_turn_start = set()
        for ci in active.field + active.base:
            self.state.present_at_turn_start.add(ci.iid)
        # Movement right grant (except first-player turn 1)
        if not (self.state.turn == 1 and active.is_first_player):
            self.grant_movement_right(active, 1)
        self._pending_standby_player = active
        self._pending_standby_step = Step.START
        self._resolve_state_based_actions()
        self.continue_standby()

    @property
    def has_pending_standby(self) -> bool:
        return self._pending_standby_player is not None

    def continue_standby(self) -> bool:
        """Resume after every Start/Draw trigger and interactive choice has finished."""
        if not self.has_pending_standby:
            return True
        if self._continuing_standby or self.triggers.has_pending() or self.standby_resolution_pending():
            return False
        active = self._pending_standby_player
        if active is not self.state.active:
            raise RuntimeError("active player changed during pending Standby")
        self._continuing_standby = True
        try:
            if self._pending_standby_step is Step.START:
                self._pending_standby_step = Step.REFRESH
                self._fire_turn_start_hooks()
                self.triggers.emit(EffectTiming.TURN_START, Context(controller=active))
                self.triggers.emit(TriggerTiming.TURN_START, Context(controller=active))
                self.triggers.resolve_all()
                if self.triggers.has_pending() or self.standby_resolution_pending():
                    return False
            if self._pending_standby_step is Step.REFRESH:
                self._set_step(Step.REFRESH)
                self._record_phase_visual_event("refresh", active)
                for ci in active.field + active.base:
                    self._refresh_rest_state(active, ci)
                    ci.summoning_sickness = False
                for force in active.forces:
                    self._refresh_rest_state(active, force)
                self._set_step(Step.DRAW)
                self._pending_standby_step = Step.MANA
                if not (self.state.turn == 1 and active.is_first_player):
                    self.draw(active, 1, deck_out_loses=True)
            if self.triggers.has_pending() or self.standby_resolution_pending():
                return False
            for holder in self.state.players:
                for ci in holder.field + holder.base + holder.forces:
                    if self._standby_activation_lock_flag(active) not in ci.flags:
                        continue
                    prefix = self._standby_activation_deadline_prefix(active)
                    deadlines = [int(f.removeprefix(prefix)) for f in ci.flags if f.startswith(prefix)]
                    if deadlines and max(deadlines) <= self.state.turn:
                        ci.flags.discard(self._standby_activation_lock_flag(active))
                        ci.flags = {flag for flag in ci.flags if not flag.startswith(prefix)}
            self._pending_standby_player = None
            self._pending_standby_step = None
            self._set_step(Step.MANA)
            self._record_phase_visual_event("mana", active)
            return True
        finally:
            self._continuing_standby = False

    def advance_from_mana(self) -> None:
        """After mana action (or skip), enter MAIN."""
        self._set_step(Step.MAIN)
        self._record_phase_visual_event("main", self.state.active)

    def end_turn(self) -> None:
        if self._pending_end_player is not None:
            raise IllegalActionError("turn end is already resolving")
        active = self.state.active
        self._set_step(Step.END)
        self._pending_end_player = active
        self._pending_end_hooks_done = False
        self.triggers.emit(EffectTiming.TURN_END, Context(controller=active))
        self.triggers.emit(TriggerTiming.TURN_END, Context(controller=active))
        self.triggers.resolve_all()
        self.continue_end_turn()

    @property
    def has_pending_end_turn(self) -> bool:
        return self._pending_end_player is not None

    def continue_end_turn(self) -> bool:
        if not self.has_pending_end_turn:
            return True
        if self.triggers.has_pending() or self.standby_resolution_pending():
            return False
        active = self._pending_end_player
        if active is not self.state.active:
            raise RuntimeError("active player changed during pending turn end")
        if not self._pending_end_hooks_done:
            self._pending_end_hooks_done = True
            self._fire_turn_end_hooks()
            if self.triggers.has_pending() or self.standby_resolution_pending():
                return False
        from zz.pc01r import clear_owner_turn_end_locks
        from zz.pc02 import clear_turn_state

        clear_owner_turn_end_locks(active)
        clear_turn_state(self.state)
        self._turn_target_restrictions.clear()
        self._scheduled_force_damage_reductions = [
            effect for effect in self._scheduled_force_damage_reductions
            if effect["end_player_side"] != active.side.name
        ]
        for ci in active.field:
            if ci.owner is active and ci.area is AreaType.FIELD and self.has_keyword(ci, Keyword.REAWAKEN):
                self.refresh_target(ci)
        active.flags.discard(self._minion_activation_lock_flag(active))
        # Update HR2 streak: did active's base contain ANY colored mana this turn?
        has_colored = any(
            self._mana_color_of(ci) != Color.COLORLESS
            for ci in active.base
        )
        if has_colored:
            active.colorless_only_streak = 0
        else:
            active.colorless_only_streak += 1
        # Drop turn-scoped buffs
        for player in self.state.players:
            player.flags = {
                flag for flag in player.flags
                if not flag.startswith(("turn:ex03_", "turn:ex04_"))
                and not (player is active and flag == "turn:player_movement_locked")
            }
            for zone in (player.field, player.base, player.hand, player.trash, player.removed):
                for ci in zone:
                    for instance in (ci, *ci.blessings):
                        instance.bp_mod = 0
                        instance.dp_mod = 0
                        turn_keywords = {
                            flag.removeprefix("turn:keyword:")
                            for flag in instance.flags
                            if flag.startswith("turn:keyword:")
                        }
                        if turn_keywords:
                            instance.extra_keywords = [
                                keyword for keyword in instance.extra_keywords
                                if keyword.name not in turn_keywords
                            ]
                        if "turn:ex04_granted_card_overlay" in instance.flags:
                            self._drop_ex04_turn_grant(instance)
                        instance.flags = {
                            flag for flag in instance.flags
                            if not flag.startswith("turn:")
                        }
        self._turn_refresh_minion_buffs.clear()
        self._turn_magic_color_restrictions.clear()
        self._scheduled_player_triggers = [
            entry for entry in self._scheduled_player_triggers
            if not (entry["active"] and active is not entry["owner"])
        ]
        self._player_damage_reduction.clear()
        self._player_damage_reduction_blocked.clear()
        self._force_damage_reduction.clear()
        self._force_damage_reduction_blocked.clear()
        self._player_healing_blocked.clear()
        self._force_healing_blocked.clear()
        self._turn_stat_modifiers.clear()
        self._pc03_attack_grants.clear()
        # Unused movement right is lost
        active.movement_right_count = 0
        active.movement_right_total = 0
        # Pass to next player
        self._pending_end_player = None
        self._pending_end_hooks_done = False
        self.state.active_idx = 1 - self.state.active_idx
        if self.state.active_idx == 0:
            self.state.turn += 1
        # Safety stop
        if self.state.turn > MAX_TURNS_SAFETY:
            raise GameOver(winner=None, reason=f"reached MAX_TURNS_SAFETY={MAX_TURNS_SAFETY}")
        self.begin_turn()
        return True

    def _mana_color_of(self, ci: CardInstance) -> Color:
        """Color this base card produces. Mana-token is colorless. HR2 override consulted."""
        return mana_color_of(ci)

    def grant_movement_right(self, player: Player, amount: int = 1) -> None:
        if amount <= 0:
            return
        player.movement_right_count += amount
        player.movement_right_total += amount

    # ---- match setup --------------------------------------------------

    def deal_opening_hand(self, player: Player) -> None:
        """Opening hand is 6 cards for both players."""
        for _ in range(6):
            self.draw(player, 1, record_event=False)

    def _mulligan_selection(self, player: Player, redraw) -> list[CardInstance]:
        if redraw is True:
            return list(player.hand)
        if redraw in (False, None):
            return []
        try:
            requested = {
                item.iid if isinstance(item, CardInstance) else int(item)
                for item in redraw
            }
        except (TypeError, ValueError) as exc:
            raise IllegalActionError("invalid mulligan selection") from exc
        hand_ids = {ci.iid for ci in player.hand}
        missing = requested - hand_ids
        if missing:
            raise IllegalActionError("mulligan selection must be cards in hand")
        return [ci for ci in player.hand if ci.iid in requested]

    def mulligan(self, player: Player, redraw=False, *, do_it: bool | None = None,
                 redraw_iids: Iterable[int] | None = None) -> None:
        """One mulligan: bottom selected hand cards, draw that many, then shuffle."""
        if do_it is not None:
            redraw = do_it
        if redraw_iids is not None:
            redraw = redraw_iids
        if player.mulligan_done:
            raise IllegalActionError("mulligan already done")
        selected = self._mulligan_selection(player, redraw)
        player.mulligan_done = True
        if not selected:
            return
        selected_ids = {ci.iid for ci in selected}
        player.hand = [ci for ci in player.hand if ci.iid not in selected_ids]
        for ci in selected:
            ci.area = AreaType.DECK
            player.deck.append(ci)
            self._record_zone_move(ci, AreaType.HAND, AreaType.DECK)
        for _ in range(len(selected)):
            self.draw(player, 1)
        self.rng.shuffle(player.deck)

    # ---- mana payment -------------------------------------------------

    def _remove_token_from_game(self, ci: CardInstance) -> None:
        owner = ci.owner
        # Tokens can also be Bless hosts.  Removing one from the field is a
        # leave-field event, regardless of whether the destination is trash,
        # base, or removed, so detach its Bless mana before clearing the zone.
        if ci.area is AreaType.FIELD:
            self._return_blessings_to_base(ci)
        for zone in (owner.field, owner.base, owner.hand, owner.trash, owner.deck, owner.removed):
            if ci in zone:
                zone.remove(ci)
        self._reset_card_zone_state(ci)
        ci.area = AreaType.REMOVED
        # A generated object ceases to exist; it is not a banished card.

    def _vanishes_on_leave_play(self, ci: CardInstance) -> bool:
        return (
            ci.card.type is CardType.MANA_TOKEN
            or ci.card.is_token
            or ci.card.id == "colorless_00_00_04_03"
        )

    def _eject_base_card(
            self,
            player: Player,
            ci: CardInstance,
            *,
            reason: str = "destroy",
            record_zone_move: bool = True,
    ) -> None:
        if ci not in player.base:
            raise IllegalActionError("replacement card not in base")
        player.base.remove(ci)
        if self._vanishes_on_leave_play(ci):
            self._remove_token_from_game(ci)
        else:
            self._reset_card_zone_state(ci)
            ci.area = AreaType.TRASH
            player.trash.append(ci)
        if record_zone_move:
            self._record_zone_move(ci, AreaType.BASE, ci.area)
        from zz.pc02 import on_base_mana_removed

        on_base_mana_removed(self, player, ci, reason=reason)

    def _eject_field_card(self, player: Player, ci: CardInstance) -> None:
        if ci.area is not AreaType.FIELD or ci not in player.field:
            raise IllegalActionError("replacement card not in field")
        # Making room is a zone change, not a destruction event. It must still
        # detach Blessings and clear field state just like other field exits.
        if ci.card.type is CardType.MANA_TOKEN or ci.card.is_token:
            self._remove_token_from_game(ci)
        else:
            player.field.remove(ci)
            self._return_blessings_to_base(ci)
            self._reset_card_zone_state(ci)
            ci.area = AreaType.TRASH
            player.trash.append(ci)
        self._record_zone_move(ci, AreaType.FIELD, ci.area, cause="replacement")

    def _make_base_space(
            self,
            player: Player,
            replace_base_iid: int | None,
            *,
            slots_needed: int = 1,
    ) -> None:
        if slots_needed < 1:
            raise IllegalActionError("base space request must need at least one slot")
        overflow = max(0, len(player.base) + slots_needed - BASE_CAP)
        if overflow == 0:
            if replace_base_iid is not None:
                raise IllegalActionError("base replacement is only legal when base is full")
            return
        if replace_base_iid is None:
            raise IllegalActionError(f"base cap {BASE_CAP} reached; choose a replacement")
        self._eject_base_card(
            player,
            self._find(player.base, replace_base_iid),
            reason="replacement",
        )

    def _field_replacement(self, player: Player, replace_field_iid: int | None) -> CardInstance | None:
        if len(player.field) < FIELD_CAP:
            if replace_field_iid is not None:
                raise IllegalActionError("field replacement is only legal when field is full")
            return None
        if replace_field_iid is None:
            raise IllegalActionError(f"field cap {FIELD_CAP} reached; choose a replacement")
        return self._find(player.field, replace_field_iid)

    def _make_field_space(self, player: Player, replace_field_iid: int | None) -> None:
        replacement = self._field_replacement(player, replace_field_iid)
        if replacement is not None:
            self._eject_field_card(player, replacement)

    def select_field_replacement_iid(self, player: Player) -> int | None:
        """Ask the Field owner to choose a capacity replacement, not an effect target."""
        if len(player.field) < FIELD_CAP:
            return None
        if self.policy_for(player) is None:
            raise IllegalActionError(f"field cap {FIELD_CAP} reached; the field owner must choose a replacement")
        selected = self.select_target(player, "ally_minion", 1, 1)
        if len(selected) != 1 or selected[0] not in player.field:
            raise IllegalActionError(f"field cap {FIELD_CAP} reached; the field owner must choose a replacement")
        return selected[0].iid

    def play_to_base(self, ci: CardInstance, replace_base_iid: int | None = None) -> None:
        """B-Minion only. Move from hand to base. Mana phase only."""
        active = self.state.active
        if self.state.step is not Step.MANA:
            raise IllegalActionError("play_to_base only legal in MANA step")
        if ci.card.type is not CardType.B_MINION:
            raise IllegalActionError("only B-Minion can be placed to base")
        if ci not in active.hand:
            raise IllegalActionError("card not in active player's hand")
        self._make_base_space(active, replace_base_iid)
        active.hand.remove(ci)
        ci.area = AreaType.BASE
        active.base.append(ci)
        # Placement starts in the active state; it is not a refresh action.
        ci.rested = False
        self._record_zone_move(ci, AreaType.HAND, AreaType.BASE)
        self._record_mana_placement(ci)
        self.triggers.emit(EffectTiming.ON_PLACE_BASE, Context(controller=active, source=ci))
        self.triggers.resolve_all()
        self.advance_from_mana()

    def _record_mana_placement(self, ci: CardInstance) -> None:
        ci.owner.flags.add(f"turn:placed_mana:{self._mana_color_of(ci).name}")
        for race in ci.card.race_jp.split("|"):
            if race:
                ci.owner.flags.add(f"turn:placed_mana_race:{race}")

    def place_colorless_mana(self, replace_base_iid: int | None = None) -> None:
        """無色マナの配置: place 1 colorless mana token to base."""
        active = self.state.active
        if self.state.step is not Step.MANA:
            raise IllegalActionError("place_colorless_mana only legal in MANA step")
        self._make_base_space(active, replace_base_iid)
        token_card = Card(id="mana_token", name_jp="無色マナ", name_en="Colorless Mana",
                          type=CardType.MANA_TOKEN, cost={})
        token = CardInstance(
            card=token_card,
            owner=active,
            iid=self.state.allocate_iid(),
            area=AreaType.BASE,
        )
        active.base.append(token)
        active.flags.add(f"turn:placed_mana:{Color.COLORLESS.name}")
        self.advance_from_mana()

    def _mana_value(self, ci: CardInstance, ci_being_paid_for: CardInstance | None = None) -> int:
        from zz.pc01r import mana_value
        from zz.pc02 import mana_value as pc02_mana_value

        rule = getattr(ci.card, "pc03_mana_value_rule", None)
        if (rule and ci_being_paid_for is not None
                and self._mana_color_of(ci) is rule["mana_color"]
                and rule["target_race"] in ci_being_paid_for.card.race_jp.split("|")):
            return rule["value"]
        return pc02_mana_value(ci, ci_being_paid_for, mana_value(ci, ci_being_paid_for))

    def _available_mana(
            self,
            player: Player,
            ci_being_paid_for: CardInstance | None = None,
    ) -> dict[Color, int]:
        """Color counts of unrested base cards."""
        pool: dict[Color, int] = {}
        for ci in player.base:
            if ci.rested:
                continue
            c = self._mana_color_of(ci)
            pool[c] = pool.get(c, 0) + self._mana_value(ci, ci_being_paid_for)
        return pool

    def _is_colorless_mana_token(self, ci: CardInstance) -> bool:
        return ci.card.type is CardType.MANA_TOKEN and self._mana_color_of(ci) is Color.COLORLESS

    def _ready_colorless_mana_token_count(self, player: Player) -> int:
        return sum(1 for ci in self._ready_base_cards(player) if self._is_colorless_mana_token(ci))

    def _colorless_counts_as_any_mana(
            self,
            player: Player,
            ci_being_paid_for: CardInstance | None,
    ) -> bool:
        if ci_being_paid_for is None:
            return False
        return self._pc04_all_colorless_is_wild(player, ci_being_paid_for) or any(
            fn(player, ci_being_paid_for)
            for kind, fn in self._passive_modifiers
            if kind == "chimera_colorless_anycolor"
        )

    def _pc04_all_colorless_is_wild(self, player: Player, card: CardInstance | None) -> bool:
        if card is None or card.card.type is not CardType.F_MINION:
            return False
        return any(
            effect.timing is EffectTiming.CONTINUOUS
            and effect.params.get("neutral_mana_any_color_for_field_minion_cost")
            and (effect.active_areas is None or source.area in effect.active_areas)
            and (effect.condition is None or effect.condition(source, self.state, Context(controller=player, source=source)))
            for source in player.field for effect in source.card.effects
        )

    def _wild_colorless_payment(self, player: Player, mana: CardInstance, card: CardInstance | None) -> bool:
        return (self._mana_color_of(mana) is Color.COLORLESS
                and (self._is_colorless_mana_token(mana) or self._pc04_all_colorless_is_wild(player, card)))

    def _consume_cost_from_pool(
            self,
            pool: dict[Color, int],
            cost: dict[Color, int],
            *,
            colorless_as_any: bool = False,
            colorless_as_any_available: int = 0,
    ) -> dict[Color, int] | None:
        pool = dict(pool)
        for color, n in cost.items():
            if color is Color.COLORLESS:
                continue
            paid = min(pool.get(color, 0), n)
            pool[color] = pool.get(color, 0) - paid
            missing = n - paid
            if missing:
                if not colorless_as_any:
                    return None
                paid_colorless = min(pool.get(Color.COLORLESS, 0), colorless_as_any_available, missing)
                pool[Color.COLORLESS] = pool.get(Color.COLORLESS, 0) - paid_colorless
                colorless_as_any_available -= paid_colorless
                missing -= paid_colorless
                if missing:
                    return None
        if sum(pool.values()) < cost.get(Color.COLORLESS, 0):
            return None
        return pool

    def _can_pay(
            self,
            player: Player,
            cost: dict[Color, int],
            ci_being_paid_for: CardInstance | None = None,
    ) -> bool:
        return self._consume_cost_from_pool(
            self._available_mana(player, ci_being_paid_for),
            cost,
            colorless_as_any=self._colorless_counts_as_any_mana(player, ci_being_paid_for),
            colorless_as_any_available=sum(self._mana_value(mana, ci_being_paid_for) for mana in self._ready_base_cards(player)
                                           if self._wild_colorless_payment(player, mana, ci_being_paid_for)),
        ) is not None

    def effective_cost(self, player: Player, ci: CardInstance) -> dict[Color, int]:
        cost = dict(ci.card.cost)
        if ci.area is AreaType.HAND and ci.card.cost_lock is not None and ci.card.cost_lock(ci, ci, self.state):
            return cost
        if any(
            source.area is AreaType.FIELD and source.owner is not player
            and ci.area is AreaType.HAND
            and any(effect.timing is EffectTiming.CONTINUOUS
                    and (effect.active_areas is None or source.area in effect.active_areas)
                    and effect.params.get("cost_change_immunity", {}).get("target_scope") == "opponent_hand"
                    and effect.params["cost_change_immunity"].get("card_type") == "field_minion"
                    and ci.card.type is CardType.F_MINION
                    for effect in source.card.effects)
            for owner in self.state.players for source in owner.field
        ):
            return cost
        if any(
            source.area is AreaType.FIELD
            and source.card.cost_lock is not None
            and source.card.cost_lock(source, ci, self.state)
            for owner in self.state.players
            for source in owner.field
        ):
            return cost
        if "turn:pc04_cost_zero" in ci.flags:
            return {}
        if (ci.area is AreaType.HAND and self._is_blue_arcana_magic(ci)
                and "turn:pc04_next_blue_arcana_magic_zero_cost" in player.flags):
            return {}
        if ci.card.id == "colorless_04_02_01_04" and "cast_cost_4_magic_this_turn" in player.flags:
            return {}
        if (
            ci.card.id == "blue_04_02_01_00"
            and self.state.active is player
            and ci.area is AreaType.HAND
            and "cast_blue_magic_this_turn" in player.flags
        ):
            self._reduce_free_cost(cost, cost.get(Color.COLORLESS, 0))
        if ci.card.id == "colorless_08_02_01_02":
            reduction = sum(len(owner.field) for owner in self.state.players)
            self._reduce_free_cost(cost, reduction)
        if ci.card.id == "colorless_012_02_01_00" and self.state.active is player:
            self._reduce_free_cost(cost, self._destroyed_forces_count() * 3)
        if ci.card.id in {"colorless_05_02_ex01_02", "colorless_08_02_ex01_00"}:
            from zz.ex01 import memoria_free_cost_reduction, twin_free_cost_reduction

            self._reduce_free_cost(cost, twin_free_cost_reduction(player, ci, self.state))
            self._reduce_free_cost(cost, memoria_free_cost_reduction(player, ci, self.state))
        if (
            ci.card.id == "yellow_04_02_01_01"
            and self.state.active is player
            and ci.area is AreaType.HAND
            and "summoned_cost_5_minion_this_turn" in player.flags
        ):
            self._reduce_free_cost(cost, cost.get(Color.COLORLESS, 0))
        for source in self.state.players[1 - self.state.players.index(player)].field:
            if source.card.id == "purple_08_02_01_00" and ci.card.type is CardType.F_MINION:
                cost[Color.COLORLESS] = cost.get(Color.COLORLESS, 0) + 1
            if (
                source.card.id == "colorless_06_02_01_03"
                and ci.area is AreaType.HAND
                and ci.card.type is CardType.F_MINION
                and not self._card_is_colored(ci.card)
            ):
                cost[Color.COLORLESS] = cost.get(Color.COLORLESS, 0) + 1
        for source in player.field:
            if source.card.id == "colorless_06_02_01_03" and self._card_is_colored(ci.card):
                self._reduce_free_cost(cost, self._destroyed_forces_count())
            if source.card.id == "yellow_05_02_00_00" and ci.card.type in (CardType.F_MINION, CardType.B_MINION):
                self._reduce_free_cost(cost, 1)
        for owner in self.state.players:
            for source in owner.field:
                if source.area is not AreaType.FIELD or source.card.cost_aura is None:
                    continue
                self._apply_cost_aura(cost, source.card.cost_aura(source, ci, self.state), source.card.id)
        if ci.area is AreaType.HAND and ci.card.cost_aura is not None:
            self._apply_cost_aura(cost, ci.card.cost_aura(ci, ci, self.state), ci.card.id)
        if ci.area is AreaType.HAND and ci.card.cost_reduction_colors:
            reduction = self.pc04_cost_reduction(player, frozenset(ci.card.cost_reduction_colors))
            if reduction > 0:
                self._apply_cost_aura(cost, -reduction, ci.card.id)
        for kind, fn in self._passive_modifiers:
            if kind == "magic_cost_reduce":
                cost = fn(ci, cost)
        from zz.pc01r import free_cost_delta
        from zz.pc02 import adjust_effective_cost

        pc01r_delta = free_cost_delta(player, ci, self.state)
        if pc01r_delta < 0:
            self._reduce_free_cost(cost, -pc01r_delta)
        elif pc01r_delta > 0:
            cost[Color.COLORLESS] = cost.get(Color.COLORLESS, 0) + pc01r_delta
        cost = {color: amount for color, amount in cost.items() if amount > 0}
        return adjust_effective_cost(player, ci, self.state, cost)

    def pc04_cost_reduction(self, owner: Player, colors: set[Color] | frozenset[Color]) -> int:
        count = 0
        for minion in owner.field:
            if minion.area is not AreaType.FIELD or minion.card.type not in (CardType.F_MINION, CardType.B_MINION):
                continue
            own_turn = self.state.active is owner
            any_color = own_turn and (getattr(minion.card, "cost_reduction_any_color", False) or any(
                effect.timing is EffectTiming.CONTINUOUS
                and effect.params.get("cost_reduction_counts_as_any_color")
                and (effect.condition is None or effect.condition(minion, self.state, Context(controller=owner, source=minion)))
                for effect in minion.card.effects
            ))
            actual_color = self._card_color(minion.card)
            if actual_color not in colors and not any_color:
                continue
            count += 1
            if own_turn:
                for effect in minion.card.effects:
                    if (effect.timing is EffectTiming.CONTINUOUS
                            and effect.params.get("cost_reduction_counts_as_two")
                            and effect.params.get("cost_reduction_color") in colors
                            and (effect.condition is None or effect.condition(minion, self.state, Context(controller=owner, source=minion)))):
                        count += 1
                        break
        return count

    def set_cost_to_zero_for_turn(self, card: CardInstance) -> None:
        self.apply_status_flag(card, "turn:pc04_cost_zero", "buff")

    def _is_blue_arcana_magic(self, card: CardInstance) -> bool:
        return (card.card.type is CardType.MAGIC and self._card_color(card.card) is Color.BLUE
                and "アルカナ" in card.card.race_jp.split("|"))

    def _apply_cost_aura(self, cost: dict[Color, int], result: Any, card_id: str) -> None:
        if isinstance(result, dict):
            replacement: dict[Color, int] = {}
            for color, amount in result.items():
                if not isinstance(color, Color):
                    raise TypeError(f"cost aura for {card_id} returned non-Color key {color!r}")
                if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
                    raise ValueError(f"cost aura for {card_id} returned invalid amount for {color}: {amount!r}")
                if amount:
                    replacement[color] = amount
            cost.clear()
            cost.update(replacement)
            return
        if isinstance(result, bool) or not isinstance(result, int):
            raise TypeError(f"cost aura for {card_id} must return int or dict[Color, int], got {type(result).__name__}")
        if result > 0:
            cost[Color.COLORLESS] = cost.get(Color.COLORLESS, 0) + result
        elif result < 0:
            self._reduce_free_cost(cost, -result)

    def _card_is_colored(self, card: Card) -> bool:
        return self._card_color(card) is not Color.COLORLESS


    def _destroyed_forces_count(self) -> int:
        return sum(1 for player in self.state.players for force in player.forces if force.destroyed)

    def _reduce_free_cost(self, cost: dict[Color, int], amount: int) -> None:
        if amount <= 0:
            return
        if Color.COLORLESS in cost:
            cost[Color.COLORLESS] = max(0, cost[Color.COLORLESS] - amount)

    def _ready_base_cards(self, player: Player) -> list[CardInstance]:
        return [ci for ci in player.base if not ci.rested]

    def _payment_total(self, cost: dict[Color, int]) -> int:
        return sum(cost.values())

    def _validate_payment_selection(
            self,
            player: Player,
            cost: dict[Color, int],
            payment_base_iids: Iterable[int],
            ci_being_paid_for: CardInstance | None = None,
    ) -> list[CardInstance]:
        try:
            selected_ids = [int(iid) for iid in payment_base_iids]
        except (TypeError, ValueError) as exc:
            raise IllegalActionError("selected mana payment is invalid") from exc
        if len(selected_ids) != len(set(selected_ids)):
            raise IllegalActionError("selected mana payment has duplicates")
        ready_by_iid = {ci.iid: ci for ci in self._ready_base_cards(player)}
        try:
            selected = [ready_by_iid[iid] for iid in selected_ids]
        except KeyError as exc:
            raise IllegalActionError("selected mana must be ready base cards") from exc
        selected_colors: dict[Color, int] = {}
        for ci in selected:
            color = self._mana_color_of(ci)
            selected_colors[color] = selected_colors.get(color, 0) + self._mana_value(ci, ci_being_paid_for)
        selected_colorless_tokens = sum(self._mana_value(ci, ci_being_paid_for) for ci in selected
                                        if self._wild_colorless_payment(player, ci, ci_being_paid_for))
        if self._consume_cost_from_pool(
            selected_colors,
            cost,
            colorless_as_any=self._colorless_counts_as_any_mana(player, ci_being_paid_for),
            colorless_as_any_available=selected_colorless_tokens,
        ) is None:
            raise IllegalActionError("selected mana does not satisfy colored cost")
        return selected

    def _default_payment_iids(
            self,
            player: Player,
            cost: dict[Color, int],
            ci_being_paid_for: CardInstance | None = None,
    ) -> list[int]:
        selected: list[CardInstance] = []
        colorless_as_any = self._colorless_counts_as_any_mana(player, ci_being_paid_for)

        def unused_ready() -> list[CardInstance]:
            selected_iids = {ci.iid for ci in selected}
            return [ci for ci in self._ready_base_cards(player) if ci.iid not in selected_iids]

        colored_surplus = 0
        for color, amount in cost.items():
            if color is Color.COLORLESS:
                continue
            paid = 0
            while paid < amount:
                match = next(
                    (ci for ci in unused_ready() if self._mana_color_of(ci) is color),
                    None,
                )
                if match is None and colorless_as_any:
                    match = next(
                        (ci for ci in unused_ready() if self._wild_colorless_payment(player, ci, ci_being_paid_for)),
                        None,
                    )
                if match is None:
                    raise IllegalActionError(f"cannot pay cost {cost}")
                selected.append(match)
                paid += self._mana_value(match, ci_being_paid_for)
            colored_surplus += max(0, paid - amount)

        free_paid = 0
        free_needed = max(0, cost.get(Color.COLORLESS, 0) - colored_surplus)
        while free_paid < free_needed:
            match = next(
                (ci for ci in unused_ready() if self._mana_color_of(ci) is Color.COLORLESS),
                None,
            )
            if match is None:
                match = next(iter(unused_ready()), None)
            if match is None:
                raise IllegalActionError(f"cannot pay cost {cost}")
            selected.append(match)
            free_paid += self._mana_value(match, ci_being_paid_for)
        return [ci.iid for ci in selected]

    def _record_summon(self, ci: CardInstance) -> None:
        if ci.card.type is CardType.F_MINION and ci not in self.state.summoned_this_turn:
            self.state.summoned_this_turn.append(ci)
        if ci.owner is self.state.active and ci.card.type in (CardType.F_MINION, CardType.B_MINION):
            if sum(ci.card.cost.values()) >= 5:
                ci.owner.flags.add("summoned_cost_5_minion_this_turn")

    def _emit_enter_field(self, player: Player, ci: CardInstance) -> None:
        if ci.area is AreaType.FIELD and ci.card.type in (CardType.B_MINION, CardType.F_MINION):
            self.triggers.emit(EffectTiming.ON_ENTER_FIELD, Context(controller=player, source=ci))

    def _emit_summon(self, player: Player, ci: CardInstance) -> None:
        # Entry reactions resolve before the summoned card's own abilities.
        # Capture the summon event now so independent listeners still see it.
        self._emit_enter_field(player, ci)
        self.triggers.emit(EffectTiming.ON_SUMMON, Context(controller=player, source=ci),
                           check_summon_entry=True)

    def payment_plan(
            self,
            player: Player,
            cost: dict[Color, int],
            ci_being_paid_for: CardInstance | None = None,
    ) -> dict:
        default = self._default_payment_iids(player, cost, ci_being_paid_for)
        colorless_as_any = self._colorless_counts_as_any_mana(player, ci_being_paid_for)
        return {
            "default": default,
            "colorlessAsAny": colorless_as_any,
            "candidates": [
                {
                    "iid": ci.iid,
                    "color": self._mana_color_of(ci).name,
                    "manaValue": self._mana_value(ci, ci_being_paid_for),
                }
                for ci in self._ready_base_cards(player)
            ],
        }

    def _pay(self, player: Player, cost: dict[Color, int],
             payment_base_iids: Iterable[int] | None = None,
             ci_being_paid_for: CardInstance | None = None) -> None:
        if payment_base_iids is not None:
            selected = self._validate_payment_selection(player, cost, payment_base_iids, ci_being_paid_for)
            for ci in selected:
                ci.rested = True
            return
        # Pay colored first (rest matching-color base cards), then free (rest any unrested)
        default_iids = self._default_payment_iids(player, cost, ci_being_paid_for)
        for ci in player.base:
            if ci.iid in default_iids:
                ci.rested = True

    # ---- card play -----------------------------------------------------

    def can_use_card(self, player: Player, ci: CardInstance) -> bool:
        from zz.pc02 import can_use_card

        if not can_use_card(player, ci, self.state):
            return False
        if ci.area is AreaType.HAND:
            original_cost = sum(ci.card.cost.values())
            for flag in player.flags:
                if flag.startswith(self.BATTLE_HAND_CARD_MIN_COST_PREFIX):
                    threshold = int(flag.removeprefix(self.BATTLE_HAND_CARD_MIN_COST_PREFIX))
                    if original_cost >= threshold:
                        return False
        if ci.card.type is CardType.MAGIC:
            card_color = self._card_color(ci.card)
            for restricted_player, allowed_colors in self._turn_magic_color_restrictions:
                if restricted_player is player and card_color not in allowed_colors:
                    return False
            for owner in self.state.players:
                for source in owner.field:
                    restriction = getattr(source.card, "magic_use_restriction", None)
                    if restriction is not None and restriction(source, player, ci, self.state):
                        return False
        return True

    def play_card(self, ci: CardInstance,
                  payment_base_iids: Iterable[int] | None = None,
                  replace_field_iid: int | None = None,
                  resolve_triggers: bool = True,
                  resolve_source_effects: bool = True) -> None:
        """Play F-Minion (summon) or Magic from hand."""
        active = self.state.active
        if self.state.step is not Step.MAIN:
            raise IllegalActionError("play_card only legal in MAIN step")
        if ci not in active.hand:
            raise IllegalActionError("card not in hand")
        if ci.card.type is CardType.B_MINION:
            raise IllegalActionError("B-Minion cannot be summoned directly; use Mana phase")
        if ci.card.type is CardType.MAGIC and not ci.card.main_timing_ok:
            raise IllegalActionError("magic card is flash-only timing")
        if ci.card.type is CardType.MAGIC and "battle:cannot_activate_magic" in active.flags:
            raise IllegalActionError("magic activation is restricted during battle")
        if not self.can_use_card(active, ci):
            raise IllegalActionError("card-specific use condition is not met")
        effective_cost = self.effective_cost(active, ci)
        if not self._can_pay(active, effective_cost, ci):
            raise IllegalActionError(f"cannot pay cost {effective_cost}")
        field_replacement = None
        if ci.card.type is CardType.F_MINION:
            field_replacement = self._field_replacement(active, replace_field_iid)
        elif replace_field_iid is not None:
            raise IllegalActionError("field replacement is only legal for field minions")
        original_cost = dict(ci.card.cost)
        self._pay(active, effective_cost, payment_base_iids=payment_base_iids, ci_being_paid_for=ci)
        from zz.pc02 import consume_cost_override

        consume_cost_override(active, ci)
        if "アルカナ" in ci.card.race_jp.split("|"):
            active.flags.add("turn:pc04_arcana_card_used")
        if field_replacement is not None:
            self._eject_field_card(active, field_replacement)
        active.hand.remove(ci)
        if ci.card.type is CardType.MAGIC:
            ctx = Context(controller=active, source=ci)
            frame = self._begin_magic_cast(ci, ctx)
            active.flags.add("cast_magic_this_turn")
            if self._card_color(ci.card) is Color.BLUE:
                active.flags.add("cast_blue_magic_this_turn")
            if resolve_source_effects:
                self._resolve_magic_source(frame)
            frame.dispatching = False
            self._finish_magic_cast_if_ready(frame)
            if resolve_triggers:
                self.triggers.resolve_all()
            if sum(original_cost.values()) >= 4:
                active.flags.add("cast_cost_4_magic_this_turn")
        else:  # F_MINION
            ci.area = AreaType.FIELD
            ci.summoning_sickness = not keyword_rules.enters_without_summoning_sickness(ci)
            active.field.append(ci)
            self._record_zone_move(ci, AreaType.HAND, AreaType.FIELD)
            self._record_summon(ci)
            self._emit_summon(active, ci)
            self.triggers.emit(TriggerTiming.ON_PLAY, Context(controller=active, source=ci))
            self.triggers.emit(EffectTiming.ON_CARD_USED, Context(controller=active, source=ci))
            if resolve_triggers:
                self.triggers.resolve_all()

    # ---- movement right ----------------------------------------------

    def move_card(self, ci: CardInstance, direction: str,
                  replace_base_iid: int | None = None,
                  replace_field_iid: int | None = None) -> None:
        active = self.state.active
        if self.state.step is not Step.MAIN:
            raise IllegalActionError("move_card only legal in MAIN step")
        if active.movement_right_count <= 0:
            raise IllegalActionError("no movement right left this turn")
        if "cannot_move" in ci.flags or ci.card.cannot_move or self._action_restricted(ci, "move"):
            raise IllegalActionError("card cannot move")
        if direction == "base_to_field":
            if ci not in active.base:
                raise IllegalActionError("card not in base")
            if not self.can_move_base_minion_to_field(active, ci):
                raise IllegalActionError("card cannot move from base to field")
            # Normal movement must carry the explicit Field replacement from
            # its action; effect-driven movement can ask its policy instead.
            self._field_replacement(active, replace_field_iid)
            self.move_base_minion_to_field(
                active, ci, rested=ci.rested, replace_field_iid=replace_field_iid,
            )
        elif direction == "field_to_base":
            if ci not in active.field:
                raise IllegalActionError("card not in field")
            if self._movement_locked(ci) or self._action_restricted(ci, "move"):
                raise IllegalActionError("card cannot move while opponent has a force")
            if ci.card.type is CardType.MANA_TOKEN or ci.card.is_token:
                raise IllegalActionError("token minions cannot move with movement right")
            self._make_base_space(active, replace_base_iid)
            active.field.remove(ci)
            self._return_blessings_to_base(ci, reserve_slots=1)
            self._reset_card_modifiers(ci)
            ci.area = AreaType.BASE
            if ci.card.retreat_enters_rested:
                ci.rested = True
            active.base.append(ci)
            self._record_zone_move(ci, AreaType.FIELD, AreaType.BASE)
            self.triggers.emit(EffectTiming.MOVE_TO_BASE,
                               Context(controller=active, source=ci))
            self.triggers.emit(TriggerTiming.MOVE_BACK,
                               Context(controller=active, source=ci))
            self.triggers.resolve_all()
        else:
            raise IllegalActionError(f"unknown direction {direction!r}")
        active.movement_right_count -= 1

    def can_bless(self, mana: CardInstance, target: CardInstance) -> bool:
        active = self.state.active
        if self.state.step is not Step.MAIN or active.movement_right_count <= 0:
            return False
        if mana not in active.base or target not in active.field:
            return False
        for player in self.state.players:
            if player is active:
                continue
            for source in player.field:
                for effect in source.card.effects:
                    if (effect.timing is EffectTiming.CONTINUOUS
                            and effect.params.get("forbid_opponent_non_core_blessing")
                            and (effect.active_areas is None or source.area in effect.active_areas)
                            and mana.card.id != effect.params.get("core_card_id")):
                        return False
        max_blessings = target.card.max_blessings
        if isinstance(max_blessings, bool) or not isinstance(max_blessings, int) or max_blessings < 0:
            raise ValueError(f"invalid max_blessings on {target.card.id}: {max_blessings!r}")
        if len(target.blessings) >= max_blessings:
            return False
        if not (self.has_keyword(mana, Keyword.KAGO) or self.has_keyword(mana, Keyword.BLESS)):
            return False
        if target.rested and not target.card.can_bless_while_rested:
            return False
        allow_rested = (
            "turn:pc02_ex02c_allow_rested_bless" in active.flags
            or any(ci.card.id == "colorless_04_02_02_03" for ci in active.field)
        )
        allow_rested_races: set[str] = set()
        for source in active.field:
            if source.area is not AreaType.FIELD:
                continue
            for effect in source.card.effects:
                if (effect.timing is EffectTiming.CONTINUOUS
                        and (effect.active_areas is None or source.area in effect.active_areas)
                        and effect.params.get("allow_rested_bless")
                        and (effect.condition is None or effect.condition(
                            source, self.state, Context(controller=active, source=source)
                        ))):
                    race = effect.params.get("allow_rested_bless_race")
                    if race:
                        allow_rested_races.add(str(race))
                    else:
                        allow_rested = True
        mana_matches_rested_race = bool(
            allow_rested_races and allow_rested_races.intersection(mana.card.race_jp.split("|"))
        )
        if mana.rested and not (allow_rested or mana_matches_rested_race):
            return False
        if target.card.ignore_bless_conditions:
            return True
        if target.card.ignore_bless_condition is not None and bool(
            target.card.ignore_bless_condition(target, mana, self.state)
        ):
            return True
        bless_condition = mana.card.bless_condition
        if bless_condition is not None:
            if not callable(bless_condition):
                raise TypeError(f"bless_condition on {mana.card.id} must be callable")
            return bool(bless_condition(mana, target, self.state))
        from zz.pc02 import bless_condition_matches

        return bless_condition_matches(mana, target)

    def convert_mana_to_core(self, owner: Player, target: CardInstance, *, source: CardInstance) -> None:
        if (not isinstance(source, CardInstance) or target not in owner.base
                or target.owner is not owner or target.area is not AreaType.BASE
                or target.card.type in (CardType.F_MINION, CardType.B_MINION)
                or self._mana_color_of(target) is not Color.COLORLESS):
            raise IllegalActionError("Core conversion requires owned colorless non-Minion Base Mana")
        from zz.cards import CARD_REGISTRY

        before = copy(target)
        target.card = CARD_REGISTRY["colorless_00_00_04_03"]
        self._record_visual_event({"type": "evolution", "side": owner.side.name,
                                   "cards": [{"before": before, "after": copy(target), "area": target.area.value}]})

    def transform_card(
            self,
            source: CardInstance,
            transformed: Card,
            *,
            target: Any = None,
    ) -> None:
        """Replace a Field Minion's card face and resolve its transform event."""
        if source.area is not AreaType.FIELD or source not in source.owner.field:
            raise IllegalActionError("only a Field Minion can transform")
        if source.card.type not in (CardType.F_MINION, CardType.B_MINION):
            raise IllegalActionError("only a Minion can transform")
        if not isinstance(transformed, Card):
            raise TypeError("transformed card must be a Card")

        self._replace_field_card_face(source, transformed)
        self.triggers.emit(
            EffectTiming.ON_TRANSFORM,
            Context(controller=source.owner, source=source, target=target),
        )
        self.triggers.resolve_all()

    def _replace_field_card_face(self, source: CardInstance, transformed: Card) -> None:
        before = deepcopy(source, {id(source.owner): source.owner})
        source.card = transformed
        self._record_visual_event({
            "type": "transform",
            "side": source.owner.side.name,
            "cards": [{"area": AreaType.FIELD.value, "before": before,
                       "after": deepcopy(source, {id(source.owner): source.owner})}],
        })

    def bless(self, mana: CardInstance, target: CardInstance) -> None:
        if not self.can_bless(mana, target):
            raise IllegalActionError("illegal Bless attachment")
        owner = mana.owner
        owner.base.remove(mana)
        mana.area = AreaType.BLESSING
        target.blessings.append(mana)
        owner.movement_right_count -= 1
        self._record_zone_move(mana, AreaType.BASE, AreaType.BLESSING)
        self.record_status_applied(target, "buff")
        from zz.pc02 import on_base_mana_removed

        on_base_mana_removed(self, owner, mana, reason="bless")
        ctx = Context(controller=owner, source=target, target=mana)
        self.triggers.emit(EffectTiming.ON_BLESS, ctx)
        self.triggers.resolve_all()

    def attach_blessing_from_outside(
            self,
            target: CardInstance,
            card_id: str,
            *,
            source: CardInstance,
            rested: bool = False,
    ) -> CardInstance | None:
        if not isinstance(source, CardInstance):
            raise IllegalActionError("outside Blessing attachment requires a card effect source")
        if target.area is not AreaType.FIELD or target not in target.owner.field:
            return None
        max_blessings = target.card.max_blessings
        if isinstance(max_blessings, bool) or not isinstance(max_blessings, int) or max_blessings < 0:
            raise ValueError(f"invalid max_blessings on {target.card.id}: {max_blessings!r}")
        if len(target.blessings) >= max_blessings:
            return None
        from zz.cards import CARD_REGISTRY

        resolved_id = self.pc03_current_card_id(target.owner, card_id)
        blessing = CardInstance(
            CARD_REGISTRY[resolved_id],
            target.owner,
            iid=self.state.allocate_iid(),
            area=AreaType.BLESSING,
            rested=rested,
        )
        target.blessings.append(blessing)
        self._record_zone_move(blessing, AreaType.OUTSIDE, AreaType.BLESSING)
        self.record_status_applied(target, "buff")
        ctx = Context(controller=target.owner, source=target, target=blessing)
        self.triggers.emit(EffectTiming.ON_BLESS, ctx)
        self.triggers.resolve_all()
        return blessing

    def attach_core_from_outside(
            self,
            target: CardInstance,
            *,
            source: CardInstance,
            rested: bool = False,
    ) -> CardInstance | None:
        return self.attach_blessing_from_outside(
            target,
            "colorless_00_00_04_03",
            source=source,
            rested=rested,
        )

    def _finish_blessing_return(
            self,
            host: CardInstance,
            mana: CardInstance,
            *,
            detached: bool = False,
    ) -> None:
        if detached:
            if mana.area is not AreaType.BLESSING:
                raise IllegalActionError("pending Bless mana is no longer attached")
        else:
            if mana not in host.blessings:
                raise IllegalActionError("Bless mana is no longer attached to its host")
            host.blessings.remove(mana)
        mana.area = AreaType.BASE
        mana.rested = True
        mana.summoning_sickness = True
        mana.owner.base.append(mana)
        self._record_zone_move(mana, AreaType.BLESSING, AreaType.BASE)
        from zz.pc02 import on_mana_moved_to_base

        on_mana_moved_to_base(self, mana.owner, mana)

    EX04_MORPHED_TURN_FLAG = "turn:ex04_morphed"
    EX04_MORPH_COUNT_PREFIX = "turn:ex04_morph_count:"

    def latest_morph_successor(self, ci: Optional[CardInstance]) -> Optional[CardInstance]:
        if ci is None:
            return None
        seen: set[int] = set()
        current = ci
        while current.iid in self._morph_redirects and current.iid not in seen:
            seen.add(current.iid)
            current = self._morph_redirects[current.iid]
        return current

    def ex04_morph_count_this_turn(self, player: Player) -> int:
        prefix = self.EX04_MORPH_COUNT_PREFIX
        counts = [
            int(flag.removeprefix(prefix))
            for flag in player.flags
            if flag.startswith(prefix) and flag.removeprefix(prefix).isdigit()
        ]
        if counts:
            return max(counts)
        return 1 if self.EX04_MORPHED_TURN_FLAG in player.flags else 0

    def _record_ex04_morph_turn_usage(self, player: Player) -> int:
        prior = self.ex04_morph_count_this_turn(player)
        prefix = self.EX04_MORPH_COUNT_PREFIX
        player.flags = {flag for flag in player.flags if not flag.startswith(prefix)}
        player.flags.add(self.EX04_MORPHED_TURN_FLAG)
        player.flags.add(f"{prefix}{prior + 1}")
        return prior

    def ex04_extra_morph_blessing(self, player: Player, host: CardInstance) -> Optional[CardInstance]:
        if (
            self.state.active is not player
            or host.owner is not player
            or host.area is not AreaType.FIELD
            or host not in player.field
        ):
            return None
        for mana in host.blessings:
            if mana.area is not AreaType.BLESSING:
                continue
            for effect in getattr(mana.card, "effects", ()):
                if (
                    effect.timing is EffectTiming.CONTINUOUS
                    and effect.params.get("ex04_allow_extra_morph_on_own_turn")
                    and (effect.active_areas is None or mana.area in effect.active_areas)
                    and (
                        effect.condition is None
                        or effect.condition(mana, self.state, Context(controller=player, source=mana))
                    )
                ):
                    return mana
        return None

    def can_morph_minion(self, player: Player, source: CardInstance) -> bool:
        if source.owner is not player or source.area is not AreaType.FIELD or source not in player.field:
            return False
        if self.EX04_MORPHED_TURN_FLAG not in player.flags:
            return True
        return self.ex04_extra_morph_blessing(player, source) is not None

    def eligible_morph_deck_targets(
            self,
            player: Player,
            *,
            colors: Optional[Iterable[Color]] = None,
            races: Iterable[str] = (),
            filter_fn: Optional[Callable[[CardInstance], bool]] = None,
    ) -> list[CardInstance]:
        allowed_colors = frozenset(colors) if colors is not None else None
        req_races = tuple(race for race in races if race)
        max_cost = len(player.base)
        out: list[CardInstance] = []
        for ci in player.deck:
            if ci.area is not AreaType.DECK or ci.owner is not player:
                continue
            if ci.card.type is not CardType.F_MINION or ci.card.is_token:
                continue
            if sum(ci.card.cost.values()) > max_cost:
                continue
            if allowed_colors is not None and self._card_color(ci.card) not in allowed_colors:
                continue
            if req_races:
                card_races = set((ci.card.race_jp or "").split("|"))
                if not all(race in card_races for race in req_races):
                    continue
            if filter_fn is not None and not filter_fn(ci):
                continue
            out.append(ci)
        return out

    def morph_from_deck(
            self,
            source: CardInstance,
            chosen: Optional[CardInstance] = None,
            *,
            colors: Optional[Iterable[Color]] = None,
            races: Iterable[str] = (),
            optional: bool = False,
            shuffle_when_no_target: bool = True,
            filter_fn: Optional[Callable[[CardInstance], bool]] = None,
    ) -> Optional[CardInstance]:
        """EX:04 KAMEN RIDER Morph: swap a Field Minion with a qualifying deck Field Minion."""
        if source.area is not AreaType.FIELD or source not in source.owner.field:
            return None
        owner = source.owner
        if not self.can_morph_minion(owner, source):
            return None
        eligible = self.eligible_morph_deck_targets(
            owner,
            colors=colors,
            races=races,
            filter_fn=filter_fn,
        )
        if chosen is None:
            if not eligible:
                if not optional and shuffle_when_no_target:
                    self.rng.shuffle(owner.deck)
                return None
            allowed_set = set(eligible)
            selected = self.select_target(
                owner,
                "deck_field_minion",
                0 if optional else 1,
                1,
                filter_fn=lambda candidate: candidate in allowed_set,
                source=source,
            )
            if not selected:
                if not optional and shuffle_when_no_target:
                    self.rng.shuffle(owner.deck)
                return None
            chosen = selected[0]
        if chosen not in eligible:
            raise IllegalActionError(f"{getattr(chosen, 'card', chosen)} is not a legal EX04 Morph target")

        prior_morph_count = self._record_ex04_morph_turn_usage(owner)
        extra_blessing = self.ex04_extra_morph_blessing(owner, source) if prior_morph_count >= 1 else None
        field_idx = owner.field.index(source)
        was_rested = source.rested
        had_summoning_sickness = source.summoning_sickness
        was_present_at_turn_start = source.iid in self.state.present_at_turn_start
        inherited_blessings = list(source.blessings)

        owner.deck.remove(chosen)
        self._reset_card_modifiers(chosen)
        source.blessings.clear()
        chosen.blessings = inherited_blessings
        chosen.area = AreaType.FIELD
        chosen.rested = was_rested
        chosen.summoning_sickness = had_summoning_sickness
        owner.field[field_idx] = chosen
        self.state.present_at_turn_start.discard(source.iid)
        if was_present_at_turn_start:
            self.state.present_at_turn_start.add(chosen.iid)

        if source.card.is_token:
            self._remove_token_from_game(source)
            self._record_zone_move(source, AreaType.FIELD, AreaType.REMOVED, cause="morph")
        else:
            self._reset_card_zone_state(source)
            source.area = AreaType.DECK
            owner.deck.append(source)
            self._record_zone_move(source, AreaType.FIELD, AreaType.DECK, cause="morph")

        self.rng.shuffle(owner.deck)
        self._record_zone_move(chosen, AreaType.DECK, AreaType.FIELD, cause="morph")
        self._morph_redirects[source.iid] = chosen

        flash_ctx = getattr(self, "_flash_ctx", None)
        if isinstance(flash_ctx, tuple) and len(flash_ctx) >= 3 and flash_ctx[1] is source:
            self._flash_ctx = (flash_ctx[0], chosen, *flash_ctx[2:])
        atk_ctx = getattr(self, "_active_attack_target_ctx", None)
        if isinstance(atk_ctx, tuple) and atk_ctx[0] is source:
            self._active_attack_target_ctx = (chosen, atk_ctx[1])

        morph_ctx = Context(controller=owner, source=chosen, target=source)
        setattr(morph_ctx, "ex04_prior_morph_count", prior_morph_count)
        setattr(morph_ctx, "ex04_extra_morph_blessing", extra_blessing)
        self.triggers.emit(EffectTiming.ON_MORPH, morph_ctx)
        self._resolve_triggers_if_idle()
        return chosen

    def put_base_card_to_field(
            self,
            player: Player,
            ci: CardInstance,
            *,
            rested: bool = False,
            replace_field_iid: Optional[int] = None,
    ) -> bool:
        """Enter Field directly from Base via a card effect (distinct from Mana Move)."""
        if ci not in player.base or ci.area is not AreaType.BASE:
            return False
        if ci.card.type is CardType.MANA_TOKEN or ci.card.is_token:
            return False
        if replace_field_iid is None:
            replace_field_iid = self.select_field_replacement_iid(player)
        replacement = self._field_replacement(player, replace_field_iid)
        player.base.remove(ci)
        if replacement is not None:
            self._eject_field_card(player, replacement)
        from zz.pc02 import on_base_mana_removed

        on_base_mana_removed(self, player, ci, reason="enter_field")
        ci.area = AreaType.FIELD
        ci.rested = rested
        ci.summoning_sickness = not keyword_rules.enters_without_summoning_sickness(ci)
        player.field.append(ci)
        self._record_zone_move(ci, AreaType.BASE, AreaType.FIELD)
        self._emit_enter_field(player, ci)
        self.triggers.resolve_all()
        return True

    def lock_next_opponent_turn_movement(self, opponent: Player) -> None:
        opponent.flags.add("pending_next_turn:movement_locked")

    def banish_blessing_mana(
            self,
            host: CardInstance,
            mana: CardInstance,
            *,
            source: CardInstance,
    ) -> None:
        if not isinstance(source, CardInstance):
            raise TypeError("Bless mana banishment requires a card effect source")
        if mana.area is not AreaType.BLESSING or mana not in host.blessings:
            raise IllegalActionError("Bless mana is not attached to this host")
        if mana.owner is not host.owner:
            raise IllegalActionError("Bless mana and host must have the same owner")
        host.blessings.remove(mana)
        self._reset_card_zone_state(mana)
        mana.area = AreaType.REMOVED
        mana.owner.removed.append(mana)
        self._record_zone_move(mana, AreaType.BLESSING, AreaType.REMOVED)

    def _return_blessings_to_base(self, host: CardInstance, *, reserve_slots: int = 0) -> None:
        if not host.blessings:
            return
        for mana in list(host.blessings):
            owner = mana.owner
            if len(owner.base) >= BASE_CAP - reserve_slots:
                replacements = self.select_target(owner, "ally_base", 1, 1)
                if replacements:
                    self._make_base_space(
                        owner,
                        replacements[0].iid,
                        slots_needed=reserve_slots + 1,
                    )
                elif self.defer_blessing_base_choice(owner):
                    # The host may leave the field before the replacement prompt resolves;
                    # keep the pending mana separate so it cannot serialize with the host.
                    host.blessings.remove(mana)
                    self.pending_blessing_returns.append((host, mana))
                    continue
                else:
                    raise IllegalActionError(
                        "Bless mana returning to a full base requires a replacement"
                    )
            self._finish_blessing_return(host, mana)

    def resolve_blessing_base_choice(
            self,
            host: CardInstance,
            mana: CardInstance,
            replacement: CardInstance,
    ) -> None:
        pending = (host, mana)
        if not self.pending_blessing_returns or self.pending_blessing_returns[0] != pending:
            raise IllegalActionError("Bless return is not awaiting a base replacement")
        if replacement not in mana.owner.base:
            raise IllegalActionError("Bless return replacement is not in the owner's base")
        self.pending_blessing_returns.pop(0)
        self._make_base_space(mana.owner, replacement.iid)
        self._finish_blessing_return(host, mana, detached=True)
        if not self.pending_blessing_returns and self._effect_resolution_depth == 0:
            self._resolve_state_based_actions()
            self._flush_pending_destroy_events()
            self.triggers.resolve_all()
            self._resolve_state_based_actions()
            self._flush_pending_rest_events()

    def create_token(
            self,
            player: Player,
            card: Card,
            *,
            rested: bool = False,
            replace_field_iid: int | None = None,
    ) -> CardInstance:
        if not card.is_token:
            from copy import copy

            card = copy(card)
            card.is_token = True
        return self._put_generated_field_minion(player, card, rested=rested,
                                                replace_field_iid=replace_field_iid)

    def _put_generated_field_minion(
            self, player: Player, card: Card, *, rested: bool = False,
            replace_field_iid: int | None = None,
    ) -> CardInstance:
        if card.type is not CardType.F_MINION:
            raise IllegalActionError("generated field card must be a Field Minion")
        self._make_field_space(player, replace_field_iid)
        minion = CardInstance(
            card=card,
            owner=player,
            iid=self.state.allocate_iid(),
            area=AreaType.FIELD,
            rested=rested,
            summoning_sickness=True,
        )
        minion.summoning_sickness = not keyword_rules.enters_without_summoning_sickness(minion)
        player.field.append(minion)
        self._record_zone_move(minion, AreaType.OUTSIDE, AreaType.FIELD)
        self._emit_enter_field(player, minion)
        return minion

    def field_spawn_count_from_base_race(self, player: Player, race: str) -> int:
        return min(FIELD_CAP, sum(race in mana.card.race_jp.split("|") for mana in player.base))

    def create_tokens(
            self,
            player: Player,
            cards: Iterable[Card],
            *,
            source: CardInstance | None = None,
            rested: bool = False,
            optional: bool = False,
            count: int | None = None,
    ) -> list[CardInstance]:
        """Create a batch of tokens through the shared full-field replacement path."""
        return self._create_field_cards(player, cards, source=source, rested=rested,
                                        optional=optional, count=count, as_tokens=True)

    def create_field_minions(
            self, player: Player, cards: Iterable[Card], *,
            source: CardInstance | None = None, rested: bool = False,
            optional: bool = False, count: int | None = None,
    ) -> list[CardInstance]:
        """Put named cards into play, preserving card identity without summoning."""
        return self._create_field_cards(player, cards, source=source, rested=rested,
                                        optional=optional, count=count, as_tokens=False)

    def create_minion_copy(self, player: Player, original: CardInstance, *, source: CardInstance) -> CardInstance:
        if not isinstance(source, CardInstance) or original.card.type is not CardType.F_MINION:
            raise IllegalActionError("copy requires a Field Minion card and effect source")
        card = copy(original.card)
        card.is_token = False
        return self.create_field_minions(player, [card], source=source)[0]

    def _create_field_cards(
            self, player: Player, cards: Iterable[Card], *,
            source: CardInstance | None, rested: bool, optional: bool,
            count: int | None, as_tokens: bool,
    ) -> list[CardInstance]:
        specs = list(cards)
        if any(card.type is not CardType.F_MINION for card in specs):
            raise IllegalActionError("generated field cards must be Field Minions")
        if not specs:
            return []
        if count is not None:
            if isinstance(count, bool) or not isinstance(count, int):
                raise IllegalActionError("token count must be an integer")
            if count < 0 or count > len(specs):
                raise IllegalActionError("token count is outside the effect range")
            specs = specs[:count]
        if not specs:
            return []
        replacements_needed = max(0, len(player.field) + len(specs) - FIELD_CAP)
        replacement_iids: list[int] = []
        create_count = len(specs)
        if replacements_needed:
            explicit_count = count is not None
            minimum_replacements = replacements_needed if explicit_count else (0 if optional else replacements_needed)
            replacements = self.select_target(
                player,
                "ally_minion",
                minimum_replacements,
                replacements_needed,
            )
            if len(replacements) < replacements_needed and (not optional or explicit_count):
                raise IllegalActionError("the field owner must choose all required replacements")
            replacement_iids = [target.iid for target in replacements]
            if optional and not explicit_count:
                open_slots = max(0, FIELD_CAP - len(player.field))
                create_count = min(len(specs), open_slots + len(replacement_iids))
        created: list[CardInstance] = []
        for card in specs[:create_count]:
            replace_iid = None
            if len(player.field) >= FIELD_CAP:
                if not replacement_iids:
                    return created
                replace_iid = replacement_iids.pop(0)
            created.append(
                (self.create_token if as_tokens else self._put_generated_field_minion)(
                    player,
                    card,
                    rested=rested,
                    replace_field_iid=replace_iid,
                )
            )
        return created

    def can_move_base_minion_to_field(self, player: Player, ci: CardInstance) -> bool:
        """Shared legality for choosing and moving a Minion Mana to Field."""
        return bool(
            ci.owner is player
            and ci.area is AreaType.BASE
            and ci in player.base
            and ci.card.type in (CardType.B_MINION, CardType.F_MINION)
            and not ci.card.is_token
            and not self.has_keyword(ci, Keyword.KAGO)
            and not self.has_keyword(ci, Keyword.BLESS)
            and not self._movement_locked(ci)
        )

    def move_base_minion_to_field(
            self,
            player: Player,
            ci: CardInstance,
            *,
            rested: bool = False,
            replace_field_iid: int | None = None,
    ) -> None:
        if ci not in player.base:
            raise IllegalActionError("card is not in base")
        if ci.card.type is CardType.MANA_TOKEN:
            raise IllegalActionError("mana tokens cannot move to field")
        if ci.card.is_token:
            raise IllegalActionError("token minions cannot move to field")
        if ci.card.type not in (CardType.B_MINION, CardType.F_MINION):
            raise IllegalActionError("only minion mana can move to field")
        if not self.can_move_base_minion_to_field(player, ci):
            raise IllegalActionError("card cannot move from base to field")
        if replace_field_iid is None:
            replace_field_iid = self.select_field_replacement_iid(player)
        replacement = self._field_replacement(player, replace_field_iid)
        # This Mana vacates Base as part of the move. A displaced host's Bless
        # can return to that slot, and cannot select the moving Mana to eject.
        player.base.remove(ci)
        if replacement is not None:
            self._eject_field_card(player, replacement)
        from zz.pc02 import on_base_mana_removed

        on_base_mana_removed(self, player, ci, reason="move_to_field")
        ci.area = AreaType.FIELD
        ci.rested = rested
        player.field.append(ci)
        self._record_zone_move(ci, AreaType.BASE, AreaType.FIELD)
        self._fire_siren_mana_hooks("minion_mana_moves_to_field", ci)
        self.triggers.emit(EffectTiming.ON_MOVE_TO_FIELD, Context(controller=player, source=ci))
        self.triggers.emit(TriggerTiming.ON_MOVE_TO_FIELD, Context(controller=player, source=ci))
        self._emit_enter_field(player, ci)
        self.triggers.resolve_all()

    def place_generated_colorless_mana(self, player: Player, replace_base_iid: int | None = None,
                                     *, rested: bool = False, mana_color: Color = Color.COLORLESS) -> CardInstance:
        self._make_base_space(player, replace_base_iid)
        token_card = Card(id="mana_token", name_jp="無色マナ", name_en="Colorless Mana",
                          type=CardType.MANA_TOKEN, cost={})
        token = CardInstance(
            card=token_card,
            owner=player,
            iid=self.state.allocate_iid(),
            area=AreaType.BASE,
            rested=rested,
        )
        token.mana_color_override = mana_color
        player.base.append(token)
        self._record_zone_move(token, AreaType.REMOVED, AreaType.BASE)
        self._record_mana_placement(token)
        return token

    def put_field_minion_from_hand(
            self,
            player: Player,
            ci: CardInstance,
            *,
            rested: bool = False,
            replace_field_iid: int | None = None,
    ) -> None:
        """Put an F-Minion from hand onto the field without paying or summoning it."""
        if ci not in player.hand:
            raise IllegalActionError("card is not in hand")
        if ci.card.type is not CardType.F_MINION:
            raise IllegalActionError("only field minions can be put onto the field")
        if replace_field_iid is None:
            replace_field_iid = self.select_field_replacement_iid(player)
        self._make_field_space(player, replace_field_iid)
        player.hand.remove(ci)
        ci.area = AreaType.FIELD
        ci.rested = rested
        ci.summoning_sickness = not keyword_rules.enters_without_summoning_sickness(ci)
        player.field.append(ci)
        self._record_zone_move(ci, AreaType.HAND, AreaType.FIELD)
        self._emit_enter_field(player, ci)
        self.triggers.resolve_all()

    def put_base_minion_from_hand(
            self,
            player: Player,
            ci: CardInstance,
            *,
            rested: bool = True,
            replace_base_iid: int | None = None,
    ) -> None:
        """Put a Minion from hand into the base without resolving placement effects."""
        if ci not in player.hand:
            raise IllegalActionError("card is not in hand")
        if ci.card.type not in (CardType.F_MINION, CardType.B_MINION):
            raise IllegalActionError("only minions can be put into the base")
        self._make_base_space(player, replace_base_iid)
        player.hand.remove(ci)
        ci.area = AreaType.BASE
        ci.rested = rested
        ci.summoning_sickness = True
        player.base.append(ci)
        self._record_zone_move(ci, AreaType.HAND, AreaType.BASE)
        self._record_mana_placement(ci)

    def place_from_deck_to_base(
            self,
            player: Player,
            ci: CardInstance,
            *,
            rested: bool = True,
            replace_base_iid: int | None = None,
    ) -> None:
        if ci not in player.deck:
            raise IllegalActionError("base card is not in deck")
        self._make_base_space(player, replace_base_iid)
        player.deck.remove(ci)
        ci.area = AreaType.BASE
        ci.rested = rested
        player.base.append(ci)
        self._record_zone_move(ci, AreaType.DECK, AreaType.BASE)
        self._record_mana_placement(ci)

    def summon_from_trash(
            self,
            player: Player,
            ci: CardInstance,
            *,
            rested: bool = False,
            replace_field_iid: int | None = None,
    ) -> None:
        if ci not in player.trash:
            raise IllegalActionError("card is not in trash")
        if ci.card.type is not CardType.F_MINION:
            raise IllegalActionError("only field minions can be summoned from trash")
        if replace_field_iid is None:
            replace_field_iid = self.select_field_replacement_iid(player)
        self._make_field_space(player, replace_field_iid)
        player.trash.remove(ci)
        ci.area = AreaType.FIELD
        ci.rested = rested
        ci.summoning_sickness = True
        player.field.append(ci)
        self._record_zone_move(ci, AreaType.TRASH, AreaType.FIELD)
        self._emit_enter_field(player, ci)
        self.triggers.resolve_all()

    def summon_from_deck(
            self,
            player: Player,
            ci: CardInstance,
            *,
            rested: bool = False,
            replace_field_iid: int | None = None,
    ) -> None:
        if ci not in player.deck:
            raise IllegalActionError("card is not in deck")
        if ci.card.type is not CardType.F_MINION:
            raise IllegalActionError("only field minions can be summoned from deck")
        if replace_field_iid is None:
            replace_field_iid = self.select_field_replacement_iid(player)
        self._make_field_space(player, replace_field_iid)
        player.deck.remove(ci)
        ci.area = AreaType.FIELD
        ci.rested = rested
        ci.summoning_sickness = True
        player.field.append(ci)
        self._record_zone_move(ci, AreaType.DECK, AreaType.FIELD)
        self._emit_enter_field(player, ci)
        self.triggers.resolve_all()

    def put_field_minion_from_deck(self, player: Player, ci: CardInstance, *, source: CardInstance,
                                   rested: bool = False) -> None:
        if not isinstance(source, CardInstance):
            raise IllegalActionError("deck placement requires a card effect source")
        self.summon_from_deck(player, ci, rested=rested)

    def morph_in_place(self, ci: CardInstance, new_card: Card) -> None:
        if ci.area is not AreaType.FIELD or ci not in ci.owner.field:
            raise IllegalActionError("only a field minion can transform")
        self._replace_field_card_face(ci, new_card)
        if Keyword.RUSH in new_card.keywords:
            ci.summoning_sickness = False
        self.triggers.emit(EffectTiming.ON_TRANSFORM, Context(controller=ci.owner, source=ci))
        self.triggers.resolve_all()
    def summon_from_hand(
            self,
            player: Player,
            ci: CardInstance,
            *,
            rested: bool = False,
            replace_field_iid: int | None = None,
            resolve_triggers: bool = True,
    ) -> None:
        if ci not in player.hand:
            raise IllegalActionError("card is not in hand")
        if ci.card.type is not CardType.F_MINION:
            raise IllegalActionError("only Field Minions can be summoned from hand")
        if replace_field_iid is None:
            replace_field_iid = self.select_field_replacement_iid(player)
        self._make_field_space(player, replace_field_iid)
        player.hand.remove(ci)
        ci.area = AreaType.FIELD
        ci.rested = rested
        ci.summoning_sickness = not keyword_rules.enters_without_summoning_sickness(ci)
        player.field.append(ci)
        self._record_zone_move(ci, AreaType.HAND, AreaType.FIELD)
        self._record_summon(ci)
        self._emit_summon(player, ci)
        self.triggers.emit(TriggerTiming.ON_PLAY, Context(controller=player, source=ci))
        self.triggers.emit(EffectTiming.ON_CARD_USED, Context(controller=player, source=ci))
        if resolve_triggers:
            self.triggers.resolve_all()

    def can_move_field_minion_to_base(self, ci: CardInstance) -> bool:
        return ci.area is AreaType.FIELD and ci in ci.owner.field and not self._movement_locked(ci)

    def move_target_to_base(
            self,
            ci: CardInstance,
            *,
            rested: bool = True,
            replace_base_iid: int | None = None,
            source: CardInstance | None = None,
    ) -> None:
        if not self.can_move_field_minion_to_base(ci):
            raise IllegalActionError("target cannot move from the field to base")
        if ci.card.is_token:
            self._remove_token_from_game(ci)
            return
        owner = ci.owner
        self._make_base_space(owner, replace_base_iid)
        owner.field.remove(ci)
        self._return_blessings_to_base(ci, reserve_slots=1)
        self._reset_card_modifiers(ci)
        ci.area = AreaType.BASE
        ci.rested = rested or bool(ci.card.retreat_enters_rested)
        owner.base.append(ci)
        self._record_zone_move(ci, AreaType.FIELD, AreaType.BASE)
        forced_by_opponent = source is not None and source.owner is not owner
        context = Context(controller=owner, source=ci)
        self.triggers.emit(EffectTiming.MOVE_TO_BASE, context, forced_base_move=forced_by_opponent)
        if not forced_by_opponent:
            self.triggers.emit(TriggerTiming.MOVE_BACK, context)
        self.triggers.resolve_all()

    def select_base_replacement_iid(
            self,
            player: Player,
            source: CardInstance | None = None,
    ) -> int | None:
        if len(player.base) < BASE_CAP:
            return None
        selected = self.select_target(player, "ally_base", 1, 1)
        if len(selected) != 1 or selected[0] not in player.base:
            raise IllegalActionError(f"base cap {BASE_CAP} reached; the base owner must choose a replacement")
        return selected[0].iid

    def move_target_to_base_asking_owner(
            self,
            ci: CardInstance,
            *,
            rested: bool = True,
            source: CardInstance | None = None,
    ) -> bool:
        if not self.can_move_field_minion_to_base(ci):
            return False
        if ci.card.is_token:
            self.move_target_to_base(ci, rested=rested, source=source)
            return True
        replace_iid = self.select_base_replacement_iid(ci.owner, source)
        self.move_target_to_base(ci, rested=rested, replace_base_iid=replace_iid, source=source)
        return True

    @staticmethod
    def base_move_entry_counts(targets: Iterable[CardInstance]) -> list[tuple[Player, int]]:
        """A token disappears, but its attached Bless Mana still returns."""
        counts: list[tuple[Player, int]] = []
        for target in targets:
            incoming = int(not target.card.is_token) + len(target.blessings)
            if not incoming:
                continue
            for index, (owner, count) in enumerate(counts):
                if owner is target.owner:
                    counts[index] = (owner, count + incoming)
                    break
            else:
                counts.append((target.owner, incoming))
        return counts

    def move_targets_to_base_asking_owners(
            self, targets: Iterable[CardInstance], *, rested: bool, source: CardInstance,
    ) -> None:
        """Resolve one effect's capacity choices before any of its targets enter Base."""
        moving = [ci for ci in targets if self.can_move_field_minion_to_base(ci)]
        replacements: list[CardInstance] = []
        for owner, count in self.base_move_entry_counts(moving):
            needed = len(owner.base) + count - BASE_CAP
            if needed <= 0:
                continue
            chosen = self.select_target(owner, "ally_base", needed, needed)
            if (len(chosen) != needed or len({ci.iid for ci in chosen}) != needed
                    or any(ci not in owner.base for ci in chosen)):
                raise IllegalActionError("base owner must choose distinct replacements")
            replacements.extend(chosen)
        for ci in replacements:
            self._eject_base_card(ci.owner, ci, reason="replacement")
        for ci in moving:
            self.move_target_to_base(ci, rested=rested, source=source)

    # ---- combat -------------------------------------------------------

    def can_attack(self, attacker: CardInstance) -> bool:
        active = self.state.active
        if self.state.turn == 1 and active.is_first_player:
            return False
        if attacker not in active.field:
            return False
        if self._action_restricted(attacker, "attack"):
            return False
        if not self._required_owner_field_races_met(attacker):
            return False
        if attacker.card.type is CardType.MANA_TOKEN:
            return False
        if attacker.card.id == "purple_02_02_01_01" and self._opponent_has_force(attacker.owner):
            return False
        if attacker.card.id == "red_01_02_01_00" and self._own_field_minion_count(attacker.owner) <= 2:
            return False
        from zz.pc01r import can_attack_or_move
        from zz.pc02 import can_attack

        if not can_attack_or_move(attacker) or not can_attack(attacker):
            return False
        if "pc02r:cannot_attack" in attacker.flags:
            return False
        if attacker.rested:
            return False
        if self.state.step is not Step.MAIN:
            return False
        return True

    def legal_attack_targets(self, attacker: CardInstance) -> list[AttackTarget]:
        from zz.enums import AttackTargetKind
        if not self.can_attack(attacker):
            return []
        opp = self.state.opponent
        cannot_attack_player = "pc02r:cannot_attack_player" in attacker.flags
        out: list[AttackTarget] = []
        for f in opp.forces:
            if not f.destroyed and not self._force_attack_restricted(attacker, f):
                out.append(AttackTarget(kind=AttackTargetKind.FORCE, ref=f))
        no_forces_left = all(f.destroyed for f in opp.forces)
        was_present_at_turn_start = attacker.iid in self.state.present_at_turn_start
        if (
            no_forces_left
            or self.has_keyword(attacker, Keyword.RUSH)
            or (not attacker.summoning_sickness and was_present_at_turn_start)
        ) and not any(flag.startswith("pc02r:cannot_attack_life:") for flag in attacker.flags):
            out.append(AttackTarget(kind=AttackTargetKind.PLAYER, ref=opp))
        return [target for target in out if not any(
            restriction(source, attacker, target, self.state)
            for player in self.state.players for source in player.field
            if source.area is AreaType.FIELD
            for restriction in [getattr(source.card, "attack_target_restriction", None)]
            if restriction is not None)]

    def legal_blockers(self, attacker: CardInstance) -> list[CardInstance]:
        from zz.pc01r import can_block
        from zz.pc02 import can_block as pc02_can_block
        from zz.enums import AttackTargetKind

        flash_ctx = getattr(self, "_flash_ctx", None)
        atk_ctx = getattr(self, "_active_attack_target_ctx", None)
        attacking_force = False
        if isinstance(flash_ctx, tuple) and len(flash_ctx) >= 3 and flash_ctx[1] is attacker:
            attacking_force = getattr(flash_ctx[2], "kind", None) is AttackTargetKind.FORCE
        elif isinstance(atk_ctx, tuple) and atk_ctx[0] is attacker:
            attacking_force = getattr(atk_ctx[1], "kind", None) is AttackTargetKind.FORCE

        if attacking_force and self.state.active is attacker.owner:
            unblockable_sources = [attacker] + [
                mana for mana in attacker.blessings if mana.area is AreaType.BLESSING
            ]
            for carrier in unblockable_sources:
                for effect in getattr(carrier.card, "effects", ()):
                    if (
                        effect.timing is EffectTiming.CONTINUOUS
                        and effect.params.get("unblockable_when_attacking_force")
                        and (effect.active_areas is None or carrier.area in effect.active_areas)
                        and (
                            effect.condition is None
                            or effect.condition(
                                carrier,
                                self.state,
                                Context(controller=attacker.owner, source=carrier, target=attacker),
                            )
                        )
                    ):
                        return []

        out = []
        for b in self.state.opponent.field:
            if any(
                aura(attacker, b, self.state)
                for source in attacker.owner.field if source.area is AreaType.FIELD
                for aura in [getattr(source.card, "blocker_aura", None)] if aura is not None
            ):
                continue
            restriction = getattr(attacker.card, "blocker_restriction", None)
            if restriction is not None and restriction(attacker, b, self.state):
                continue
            if self._action_restricted(b, "block"):
                continue
            if b.card.id == "purple_02_02_01_01" and self._opponent_has_force(b.owner):
                continue
            if not keyword_rules.can_block_attacker(
                    b,
                    attacker,
                    self.state.active,
                    keyword_fn=self.has_keyword,
            ):
                continue
            if not can_block(attacker, b, self.state):
                continue
            if not pc02_can_block(attacker, b, self.state):
                continue
            dragon_only = any(
                flag.startswith("pc02r:dragon_blockers_only:")
                for flag in attacker.flags
            )
            if dragon_only and self.state.active is attacker.owner and not any(
                race in b.card.race_jp for race in ("ドラゴン", "ドラゴニュート")
            ):
                continue
            out.append(b)
        return out

    def _opponent_has_force(self, player: Player) -> bool:
        opponent = self.state.players[1 - self.state.players.index(player)]
        return any(not force.destroyed for force in opponent.forces)

    def _movement_locked(self, ci: CardInstance) -> bool:
        from zz.pc01r import can_attack_or_move

        if "turn:player_movement_locked" in ci.owner.flags:
            return True
        return self._action_restricted(ci, "move") or (
            ("cannot_move" in ci.flags or ci.card.cannot_move)
            or
            ci.card.id == "purple_02_02_01_01" and self._opponent_has_force(ci.owner)
        ) or not can_attack_or_move(ci) or "pc02r:cannot_move" in ci.flags

    def _action_restricted(self, target: CardInstance, action: str) -> bool:
        if (
            action == "move"
            and target.area is AreaType.FIELD
            and target.card.cannot_move_on_own_turn
            and self.state.active is target.owner
        ):
            return True
        if any(flag.startswith(f"pc04:action_lock:{action}:") for flag in target.flags):
            return True
        if (
            action in {"attack", "block"}
            and target.area is AreaType.FIELD
            and target.card.type in (CardType.F_MINION, CardType.B_MINION)
            and self._card_color(target.card) is not Color.COLORLESS
            and self.TURN_COLORED_MINIONS_CANNOT_ATTACK_OR_BLOCK_FLAG in target.owner.flags
        ):
            return True
        for owner in self.state.players:
            for source in owner.field:
                restriction = source.card.action_restriction
                if restriction is not None and restriction(source, target, action, self.state):
                    return True
        return False

    def _required_owner_field_races_met(self, attacker: CardInstance) -> bool:
        for effect in attacker.card.effects:
            if effect.timing is not EffectTiming.CONTINUOUS:
                continue
            active_areas = effect.active_areas
            if active_areas is not None and attacker.area not in active_areas:
                continue
            required_race = effect.params.get("requires_owner_field_race_to_attack")
            if required_race is None:
                continue
            if not isinstance(required_race, str) or not required_race:
                raise ValueError(
                    f"invalid requires_owner_field_race_to_attack on {attacker.card.id}: {required_race!r}"
                )
            if not any(
                minion.card.type is CardType.F_MINION
                and required_race in minion.card.race_jp.split("|")
                for minion in attacker.owner.field
            ):
                return False
        return True

    def _own_field_minion_count(self, player: Player) -> int:
        return sum(
            1
            for ci in player.field
            if ci.card.type is not CardType.MANA_TOKEN
        )

    def _force_attack_restricted(self, attacker: CardInstance, force: ForceInstance) -> bool:
        from zz.pc02 import can_attack_force

        if not can_attack_force(attacker):
            return True
        if sum(attacker.card.cost.values()) > 5:
            return False
        return any(
            source.card.id == "white_04_02_01_01" and source.owner is force.owner
            for source in force.owner.field
        )

    def required_blockers(self, attacker: CardInstance, blockers: list[CardInstance]) -> list[CardInstance]:
        if not blockers:
            return []
        forced_iid = next((flag.rsplit(":", 1)[1] for flag in attacker.flags
                           if flag.startswith(("force_block_iid:", "battle:force_block_iid:"))), None)
        if forced_iid is not None:
            forced = next((blocker for blocker in blockers if str(blocker.iid) == forced_iid), None)
            if forced is not None:
                return [forced]
        must_blockers = [blocker for blocker in blockers if "turn:must_block" in blocker.flags]
        if must_blockers:
            return must_blockers
        if "must_be_blocked" in attacker.flags or "battle:must_be_blocked" in attacker.flags:
            return list(blockers)
        if any(source.card.id == "white_08_02_01_00" and source.owner is attacker.owner for source in attacker.owner.field):
            return list(blockers)
        if "hunter_must_be_blocked" in attacker.owner.flags and "ハンター" in attacker.card.race_jp:
            return list(blockers)
        return []

    def require_current_battle_blocker(self, *, attacker: CardInstance, target: CardInstance) -> None:
        if (attacker.area is not AreaType.FIELD or attacker not in attacker.owner.field
                or target.area is not AreaType.FIELD or target not in target.owner.field
                or target.owner is attacker.owner):
            raise IllegalActionError("forced blocker requires an attacker and opposing Field Minion")
        attacker.flags = {flag for flag in attacker.flags if not flag.startswith("battle:force_block_iid:")}
        attacker.flags.add(f"battle:force_block_iid:{target.iid}")

    def must_block(self, attacker: CardInstance, blockers: list[CardInstance]) -> bool:
        return bool(self.required_blockers(attacker, blockers))

    def can_decline_block(self, attacker: CardInstance, blockers: list[CardInstance]) -> bool:
        return not self.must_block(attacker, blockers)

    def forced_blocker(self, attacker: CardInstance, blockers: list[CardInstance]) -> CardInstance | None:
        required = self.required_blockers(attacker, blockers)
        if required:
            return required[0]
        return None

    def _damage_player(
            self,
            player: Player,
            amount: int,
            source,
            *,
            damage_kind: str = "effect",
    ) -> None:
        # Damage hits any active Force first... but for direct attacks the target was already chosen.
        # This helper only used for direct player attacks (no Forces left, or attacker bypasses).
        if amount <= 0:
            return
        if player.side.name in self._next_player_life_damage_prevention:
            self._next_player_life_damage_prevention.remove(player.side.name)
            self._record_visual_event({
                "type": "damage_prevented",
                "targetKind": "player",
                "side": player.side.name,
                "source": source,
            })
            return
        reduction_blocked = id(player) in self._player_damage_reduction_blocked
        if not reduction_blocked:
            amount = self._force_reduced_player_damage(player, amount, source, damage_kind)
            if damage_kind == "minion_dp":
                from zz.pc01r import adjust_minion_dp_damage

                amount = adjust_minion_dp_damage(self.state, amount, source)
            amount = max(0, amount - self._yakutzork_player_damage_reduction(player))
            amount = max(0, amount - self._player_damage_reduction.get(id(player), 0))
        if amount <= 0:
            return
        player.life = max(0, player.life - amount)
        player.flags.add(self._player_damage_marker())
        self._record_visual_event({
            "type": "damage",
            "targetKind": "player",
            "side": player.side.name,
            "amount": amount,
        })
        self._emit_damage(
            EffectTiming.ON_DAMAGE_PLAYER,
            source,
            player,
            amount=amount,
            damage_kind=damage_kind,
        )
        if player.life <= 0:
            winner = self.state.players[1 - self.state.players.index(player)]
            raise GameOver(winner=winner, reason=f"{player.name} player life <= 0")

    def _damage_force(
            self,
            fi: ForceInstance,
            amount: int,
            source,
            *,
            damage_kind: str = "effect",
    ) -> int:
        """Return spillover (excess damage after Force life is depleted)."""
        if amount <= 0:
            return 0
        if fi.destroyed:
            return amount
        if id(fi) not in self._force_damage_reduction_blocked:
            scheduled_reduction = max(
                (
                    int(effect["amount"])
                    for effect in self._scheduled_force_damage_reductions
                    if effect["player_side"] == fi.owner.side.name
                ),
                default=0,
            )
            card_reduction = max((int(reducer(permanent, fi, source, damage_kind, self.state))
                                  for player in self.state.players for permanent in player.field
                                  if permanent.area is AreaType.FIELD
                                  for reducer in [getattr(permanent.card, "force_damage_reducer", None)]
                                  if reducer is not None), default=0)
            reduction = max(self._force_damage_reduction.get(id(fi), 0), scheduled_reduction, card_reduction)
            amount = max(0, amount - reduction)
        if amount <= 0:
            return 0
        absorbed = min(fi.life, amount)
        fi.life -= absorbed
        self._record_visual_event({
            "type": "damage",
            "targetKind": "force",
            "side": fi.owner.side.name,
            "forceId": fi.force.id,
            "amount": absorbed,
        })
        spill = amount - absorbed
        if fi.life <= 0:
            self._destroy_force(fi, source=source, damage_kind=damage_kind)
        self._emit_damage(
            EffectTiming.ON_DAMAGE_FORCE,
            source,
            fi,
            amount=absorbed,
            damage_kind=damage_kind,
        )
        return spill

    def _emit_damage(
            self,
            timing: EffectTiming,
            source,
            target,
            *,
            amount: int,
            damage_kind: str = "effect",
    ) -> None:
        controller = (
            source.owner
            if isinstance(source, CardInstance)
            else target if isinstance(target, Player) else target.owner
        )
        ctx = Context(controller=controller, source=source, target=target)
        setattr(ctx, "damage_kind", damage_kind)
        setattr(ctx, "damage_amount", amount)
        self.triggers.emit(timing, ctx)
        self.triggers.resolve_all()
        from zz.pc02 import on_damage_resolved

        on_damage_resolved(self, source, target, amount)

    def _emit_battle_win(self, winner: CardInstance, loser: CardInstance) -> None:
        if winner.area is not AreaType.FIELD:
            return
        self.triggers.emit(
            EffectTiming.ON_BATTLE_WIN,
            Context(controller=winner.owner, source=winner, target=loser),
        )
        self.triggers.resolve_all()
        from zz.pc01r import battle_win_damage_enabled

        if battle_win_damage_enabled(winner.owner):
            self._damage_player(
                self.state.players[1 - self.state.players.index(winner.owner)],
                1,
                source=winner,
            )

    def _destroy_force(self, fi: ForceInstance, source, *, damage_kind: str = "effect") -> None:
        fi.destroyed = True
        fi.rested = True
        # Fire on_destroy in rested state (rulebook page 8 footnote)
        suppress_force_destroy = (
            damage_kind == "minion_dp"
            and self.state.active is getattr(source, "owner", None)
            and isinstance(source, CardInstance)
            and any(mana.card.id == "purple_00_01_02r_00" for mana in source.blessings)
        )
        if fi.force.on_destroy is not None and not suppress_force_destroy:
            fi.force.on_destroy(fi, self.state, Context(controller=fi.owner, source=source))
        # Unregister passive
        self._passive_modifiers = [
            (kind, fn) for kind, fn in self._passive_modifiers
            if getattr(fn, "_force_iid", None) != id(fi)
        ]
        self.triggers.emit(
            EffectTiming.ON_FORCE_DESTROYED,
            Context(controller=fi.owner, source=source, target=fi),
        )
        self._resolve_triggers_if_idle()

    def declare_attack(self, attacker: CardInstance, target: AttackTarget,
                       resolve_triggers: bool = True) -> None:
        """Attack Declaration Step: rest attacker and fire ON_ATTACK triggers."""
        from zz.enums import AttackTargetKind
        if not self.can_attack(attacker):
            raise IllegalActionError("attacker cannot attack")
        if not any(candidate.kind is target.kind and candidate.ref is target.ref
                   for candidate in self.legal_attack_targets(attacker)):
            raise IllegalActionError("illegal attack target")
        self._active_attack_target_ctx = (attacker, target)
        self.rest_target(attacker)
        self.triggers.emit(EffectTiming.ON_ATTACK,
                           Context(controller=self.state.active,
                                   source=attacker, target=target.ref))
        self.triggers.emit(TriggerTiming.ON_ATTACK,
                           Context(controller=self.state.active,
                                   source=attacker, target=target.ref))
        if resolve_triggers:
            self.triggers.resolve_all()

    def declare_block(self, attacker: CardInstance, target: AttackTarget,
                      blocker: CardInstance | None) -> CardInstance | None:
        attacker = self.latest_morph_successor(attacker)
        if attacker is None or attacker.area is not AreaType.FIELD:
            return None
        blockers = self.legal_blockers(attacker)
        required = self.required_blockers(attacker, blockers)
        if blocker is None and required:
            blocker = required[0]
        if blocker is None:
            return None
        if blocker not in blockers or (required and blocker not in required):
            raise IllegalActionError("illegal blocker")
        self.rest_target(blocker)
        context = Context(controller=blocker.owner, source=blocker, target=attacker,
                          attack_target=getattr(self, "_pc02_attack_target_override", target))
        self.triggers.emit(EffectTiming.ON_BLOCK, context)
        self.triggers.emit(TriggerTiming.ON_BLOCK, context)
        self.triggers.emit(
            EffectTiming.ON_BLOCKED,
            Context(
                controller=attacker.owner,
                source=attacker,
                target=blocker,
                attack_target=getattr(self, "_pc02_attack_target_override", target),
            ),
        )
        self.triggers.resolve_all()
        return self.latest_morph_successor(blocker)

    def _clear_battle_effects(self) -> None:
        """Clear battle-scoped player/card flags and battle stat modifiers."""
        for player in self.state.players:
            player.flags = {flag for flag in player.flags if not flag.startswith("battle:")}
            for zone in (player.field, player.base, player.hand, player.trash, player.deck, player.removed):
                for ci in zone:
                    ci.battle_bp_mod = 0
                    ci.battle_dp_mod = 0
                    ci.flags = {flag for flag in ci.flags if not flag.startswith("battle:")}

    def resolve_attack_after_flash(self, attacker: CardInstance, target: AttackTarget,
                                   blocker: Optional[CardInstance] = None, *,
                                   block_declared: bool = False) -> dict[str, Any] | None:
        try:
            if not block_declared:
                blocker = self.declare_block(attacker, target, blocker)
            return self._resolve_attack_after_flash(attacker, target, blocker)
        finally:
            self._clear_battle_effects()

    def _resolve_attack_after_flash(self, attacker: CardInstance, target: AttackTarget,
                                    blocker: Optional[CardInstance] = None) -> dict[str, Any] | None:
        """Block and Battle Resolution steps after Flash has finished."""
        from zz.enums import AttackTargetKind
        attacker = self.latest_morph_successor(attacker)
        if blocker is not None:
            blocker = self.latest_morph_successor(blocker)
        target = getattr(self, "_pc02_attack_target_override", target)
        if hasattr(self, "_pc02_attack_target_override"):
            delattr(self, "_pc02_attack_target_override")
        if attacker is None or attacker.area is not AreaType.FIELD:
            self._active_attack_target_ctx = None
            return
        try:
            return self._execute_resolved_attack_after_flash(attacker, target, blocker)
        finally:
            self._active_attack_target_ctx = None

    def _execute_resolved_attack_after_flash(self, attacker: CardInstance, target: AttackTarget,
                                             blocker: Optional[CardInstance] = None) -> dict[str, Any] | None:
        from zz.enums import AttackTargetKind
        if blocker is not None:
            if blocker.area is not AreaType.FIELD:
                return
            self._apply_player_blocked_attack_effects(attacker, blocker)
            # 4. Minion battle compares BP against BP.
            from zz.pc01r import battle_outcome_override
            from zz.pc02 import battle_outcome_override as pc02_battle_outcome_override

            android_wins = (self.state.active is attacker.owner
                and "アンドロイド" in attacker.card.race_jp.split("|")
                and any(getattr(ci.card, "pc03_android_battle_win", False)
                        for ci in attacker.owner.field if ci.area is AreaType.FIELD))
            override = (True, False) if android_wins else pc02_battle_outcome_override(attacker, blocker, self.state)
            if override is None:
                override = battle_outcome_override(attacker, blocker)
            attacker_bp = self.effective_bp(attacker)
            blocker_bp = self.effective_bp(blocker)
            if override is None:
                atk_dest = attacker_bp >= blocker_bp
                blk_dest = blocker_bp >= attacker_bp
            else:
                atk_dest, blk_dest = override
            attacker_death_blow = self._should_death_blow_destroy(attacker, blocker, self.state.active)
            blocker_death_blow = self._should_death_blow_destroy(blocker, attacker, self.state.active)
            spill_damage = max(0, self.effective_dp(attacker) - self.effective_dp(blocker))
            penetrate_spill = (
                atk_dest
                and not blk_dest
                and self.has_keyword(attacker, Keyword.PENETRATE)
                and spill_damage > 0
            )
            if atk_dest and not blk_dest:
                self._emit_battle_win(attacker, blocker)
            elif blk_dest and not atk_dest:
                self._emit_battle_win(blocker, attacker)
            self._enter_effect_resolution()
            # Both sources still have their battle identity here, even when
            # the first destruction below resets a temporary color or owner.
            visual_sources = (self._visual_source_card(attacker), self._visual_source_card(blocker))
            try:
                if atk_dest:
                    self._destroy(
                        blocker, source=attacker, operation="battle",
                        battle_participants=(attacker, blocker),
                        visual_source=visual_sources[0],
                    )
                if blk_dest:
                    self._destroy(
                        attacker, source=blocker, operation="battle",
                        battle_participants=(attacker, blocker),
                        visual_source=visual_sources[1],
                    )
            finally:
                self._leave_effect_resolution()
            if penetrate_spill:
                # Penetrate is won-battle damage, so Minotauros sees it as DP damage.
                # The defeated blocker must already have left the Field.
                self._apply_penetrate_spill_to_original_target(attacker, target, spill_damage)
            self.triggers.resolve_all()
            self._apply_death_blow(
                attacker,
                blocker,
                first_active=attacker_death_blow,
                second_active=blocker_death_blow,
                visual_sources=visual_sources,
            )
            self._destroy_maddoll_after_battle(attacker, blocker)
            return {
                "attackerBp": attacker_bp,
                "blockerBp": blocker_bp,
                "outcomeOverride": override is not None,
                "wouldDestroyAttacker": blk_dest,
                "wouldDestroyBlocker": atk_dest,
                "attackerAreaAfterBattle": attacker.area.value,
                "blockerAreaAfterBattle": blocker.area.value,
            }
        else:
            # 4. Unblocked: damage to player/force = attacker.DP per rulebook p20
            if target.kind is AttackTargetKind.MINION:
                # TBD: rulebook may forbid direct minion targeting; keep path using BP
                # since unblocked-to-minion is modeled as a direct combat exchange.
                ref = target.ref
                visual_sources = (self._visual_source_card(attacker), self._visual_source_card(ref))
                if self.effective_bp(attacker) >= self.effective_dp(ref):
                    self._destroy(
                        ref, source=attacker, operation="battle",
                        battle_participants=(attacker, ref),
                        visual_source=visual_sources[0],
                    )
                if self.effective_bp(ref) >= self.effective_dp(attacker):
                    self._destroy(
                        attacker, source=ref, operation="battle",
                        battle_participants=(attacker, ref),
                        visual_source=visual_sources[1],
                    )
                self._apply_death_blow(attacker, ref, visual_sources=visual_sources)
                self._destroy_maddoll_after_battle(attacker, ref)
            elif target.kind is AttackTargetKind.FORCE:
                self._damage_force(
                    target.ref,
                    self.effective_dp(attacker),
                    source=attacker,
                    damage_kind="minion_dp",
                )
                self._destroy_maddoll_after_battle(attacker)
            elif target.kind is AttackTargetKind.PLAYER:
                self._damage_player(
                    self.state.opponent,
                    self.effective_dp(attacker),
                    source=attacker,
                    damage_kind="minion_dp",
                )
                self._destroy_maddoll_after_battle(attacker)

    def attack(self, attacker: CardInstance, target: AttackTarget,
               blocker: Optional[CardInstance] = None) -> None:
        """Full attack sequence for CLI/policy-driven play."""
        self.declare_attack(attacker, target)
        attacker = self.latest_morph_successor(attacker)
        self.run_flash(triggered_by=("attack", attacker, target))
        attacker = self.latest_morph_successor(attacker)
        if blocker is not None:
            blocker = self.latest_morph_successor(blocker)
        self.resolve_attack_after_flash(attacker, target, blocker)

    def _spill_to_player_or_force(
            self,
            player: Player,
            amount: int,
            source,
            *,
            damage_kind: str = "effect",
    ) -> None:
        for f in player.forces:
            if not f.destroyed:
                amount = self._damage_force(f, amount, source=source, damage_kind=damage_kind)
                if amount <= 0:
                    return
        if amount > 0:
            self._damage_player(player, amount, source=source, damage_kind=damage_kind)

    def _apply_penetrate_spill_to_original_target(
            self,
            attacker: CardInstance,
            target: AttackTarget,
            amount: int,
    ) -> None:
        from zz.enums import AttackTargetKind

        if target.kind is AttackTargetKind.PLAYER:
            self._damage_player(self.state.opponent, amount, source=attacker, damage_kind="minion_dp")
        elif target.kind is AttackTargetKind.FORCE:
            self._damage_force(target.ref, amount, source=attacker, damage_kind="minion_dp")

    def _apply_player_blocked_attack_effects(self, attacker: CardInstance, blocker: CardInstance) -> None:
        if "turn:arondai_player_attack" in attacker.owner.flags:
            self._damage_player(blocker.owner, 1, source=attacker)

    def _apply_death_blow(
            self,
            first: CardInstance,
            second: CardInstance,
            *,
            first_active: bool | None = None,
            second_active: bool | None = None,
            visual_sources: tuple[dict[str, Any], dict[str, Any]] | None = None,
    ) -> None:
        active = self.state.active
        if visual_sources is None:
            visual_sources = (self._visual_source_card(first), self._visual_source_card(second))
        if first_active is None:
            first_active = self._should_death_blow_destroy(first, second, active)
        if second_active is None:
            second_active = self._should_death_blow_destroy(second, first, active)
        if first_active:
            self._destroy(
                second, source=first, operation="battle",
                battle_participants=(first, second),
                visual_source=visual_sources[0],
            )
        if second_active:
            self._destroy(
                first, source=second, operation="battle",
                battle_participants=(first, second),
                visual_source=visual_sources[1],
            )

    def _destroy_maddoll_after_battle(self, *participants: CardInstance) -> None:
        for ci in participants:
            if ci.card.id == "purple_01_02_01_00" and ci.area is AreaType.FIELD:
                self._destroy(ci, source=ci)

    def _should_death_blow_destroy(
            self,
            source: CardInstance,
            opponent: CardInstance,
            active: Player,
    ) -> bool:
        from zz.pc02 import death_blow_active

        return (
            death_blow_active(source, active, self.state)
            and source.card.type in {CardType.F_MINION, CardType.B_MINION}
            and opponent.card.type in {CardType.F_MINION, CardType.B_MINION}
            and self.has_keyword(source, Keyword.DEATH_BLOW)
        )

    def _destroy(
            self,
            ci: CardInstance,
            source,
            *,
            operation: str = "destroy",
            battle_participants: tuple[CardInstance, CardInstance] | None = None,
            visual_source: dict[str, Any] | None = None,
    ) -> None:
        if operation not in ("destroy", "battle"):
            raise ValueError(f"invalid destruction operation: {operation!r}")
        if ci.area is AreaType.BASE and ci in ci.owner.base:
            self.destroy_events.append(ci)
            self._record_visual_event({
                "type": "destroy",
                "card": ci,
                "fromArea": AreaType.BASE.value,
                "cause": ("battle" if operation == "battle" else "self" if source is ci
                          else "rule" if source is None else "effect"),
                "sourceCard": visual_source if visual_source is not None else self._visual_source_card(source),
            })
            self._eject_base_card(ci.owner, ci, reason="destroy", record_zone_move=False)
            return
        if ci.area is not AreaType.FIELD:
            return
        if operation == "battle" and self.is_protected_from_card_effect(
            ci,
            source=source if isinstance(source, CardInstance) else None,
            operation=operation,
        ):
            return
        owner = ci.owner
        self.destroy_events.append(ci)
        self._record_visual_event({
            "type": "destroy",
            "card": ci,
            "cause": ("battle" if operation == "battle" else "self" if source is ci
                      else "rule" if source is None else "effect"),
            "sourceCard": visual_source if visual_source is not None else self._visual_source_card(source),
        })
        ctx = Context(
            controller=owner,
            source=source,
            target=ci,
            battle_participants=battle_participants,
            effect_carrier=ci,
            effect_source=ci,
            effect_source_area=AreaType.FIELD,
        )
        setattr(ctx, "destroy_return_to_hand", "pc04:destroy_return_to_hand" in ci.flags)
        # Destruction grants belong to the host before cleanup detaches its Mana.
        ctx.blessing_destroy_effects = self.triggers.capture_blessing_source_effects(ci, EffectTiming.ON_DESTROY, ctx)
        had_blessed_return = ci.card.id == "yellow_05_02_02_00" and bool(ci.blessings)
        if ci.card.is_token:
            self._remove_token_from_game(ci)
        else:
            if ci in owner.field:
                owner.field.remove(ci)
            self._return_blessings_to_base(ci)
            self._reset_card_zone_state(ci)
            ci.area = AreaType.TRASH
            owner.trash.append(ci)
        setattr(ctx, "blessed_return_to_hand", had_blessed_return)
        self._pending_destroy_events.append((ci, ctx))
        if self._effect_resolution_depth == 0 and not self.pending_blessing_returns:
            self._flush_pending_destroy_events()
            self.triggers.resolve_all()
            self._resolve_state_based_actions()

    def _resolve_destroy_event(self, ci: CardInstance, ctx: Context) -> None:
        self._resolve_source_effects(ci, EffectTiming.ON_DESTROY, ctx)
        self._resolve_source_triggers(ci, TriggerTiming.ON_DESTROY, ctx)
        if getattr(ctx, "destroy_return_to_hand", False):
            def return_destroyed(source: CardInstance, _state: GameState, _ctx: Context) -> None:
                if source in source.owner.trash:
                    self.add_to_hand(source.owner, source, from_area=AreaType.TRASH)

            granted = EffectSpec(EffectTiming.ON_DESTROY, return_destroyed,
                                 official_effect="このミニオンを手札に戻す。", official_timing="破壊時")
            self.triggers.enqueue_source_effects(ci, EffectTiming.ON_DESTROY, ctx, [granted], after_pending=True)
        self.triggers.enqueue_captured_effects(ctx.blessing_destroy_effects)
        self.triggers.emit(EffectTiming.ON_DESTROY, ctx, exclude_instance=ci)
        self.triggers.emit(TriggerTiming.ON_DESTROY, ctx, exclude_instance=ci)
        from zz.pc02 import on_minion_destroyed

        on_minion_destroyed(self, ci)

    # ---- top-level action API ----------------------------------------

    def legal_actions(self) -> list[Action]:
        active = self.state.active
        out: list[Action] = []
        if self.state.step is Step.MANA:
            for ci in active.hand:
                if ci.card.type is not CardType.B_MINION:
                    continue
                if len(active.base) < BASE_CAP:
                    out.append(Action(kind="play_to_base", payload={"iid": ci.iid}))
                else:
                    for base_ci in active.base:
                        out.append(Action(
                            kind="play_to_base",
                            payload={
                                "iid": ci.iid,
                                "replace_base_iid": base_ci.iid,
                                "base_card_iid": base_ci.iid,
                            },
                        ))
            if len(active.base) < BASE_CAP:
                out.append(Action(kind="place_colorless_mana"))
            else:
                for base_ci in active.base:
                    out.append(Action(
                        kind="place_colorless_mana",
                        payload={
                            "replace_base_iid": base_ci.iid,
                            "base_card_iid": base_ci.iid,
                        },
                    ))
            if len(active.base) >= BASE_CAP:
                out.append(Action(kind="skip_mana"))
            # HR2: 後攻 player with 2+ consecutive colorless-only turns may swap a base card's color
            if not active.is_first_player and active.colorless_only_streak >= 2:
                for ci in active.base:
                    if self._mana_color_of(ci) is not Color.COLORLESS:
                        continue
                    for color in [Color.RED, Color.YELLOW, Color.WHITE,
                                   Color.GREEN, Color.BLUE, Color.PURPLE]:
                        out.append(Action(kind="swap_mana_color",
                                          payload={"base_card_iid": ci.iid,
                                                   "new_color": color.value}))
            return out
        if self.state.step is Step.MAIN:
            # Summon F-Minion / play Magic (main-timing)
            for ci in active.hand:
                if ci.card.type is CardType.B_MINION:
                    continue
                if not self.can_use_card(active, ci):
                    continue
                cost = self.effective_cost(active, ci)
                if not self._can_pay(active, cost, ci):
                    continue
                if ci.card.type is CardType.F_MINION and len(active.field) >= FIELD_CAP:
                    for field_ci in active.field:
                        out.append(Action(
                            kind="play_card",
                            payload={"iid": ci.iid, "replace_field_iid": field_ci.iid},
                        ))
                    continue
                if ci.card.type is CardType.MAGIC and (not ci.card.main_timing_ok or "battle:cannot_activate_magic" in active.flags):
                    continue
                out.append(Action(kind="play_card", payload={"iid": ci.iid}))
            # Movement Right
            if active.movement_right_count > 0:
                for mana in active.base:
                    for target in active.field:
                        if self.can_bless(mana, target):
                            out.append(Action(
                                kind="bless",
                                payload={"iid": mana.iid, "mana_iid": mana.iid, "target_iid": target.iid},
                            ))
                for ci in active.base:
                    if not self.can_move_base_minion_to_field(active, ci):
                        continue
                    if len(active.field) < FIELD_CAP:
                        out.append(Action(kind="move_card",
                                          payload={"iid": ci.iid, "direction": "base_to_field"}))
                    else:
                        for field_ci in active.field:
                            out.append(Action(
                                kind="move_card",
                                payload={
                                    "iid": ci.iid,
                                    "direction": "base_to_field",
                                    "replace_field_iid": field_ci.iid,
                                },
                            ))
                for ci in active.field:
                    if self._movement_locked(ci) or self._action_restricted(ci, "move"):
                        continue
                    if ci.card.type is CardType.MANA_TOKEN or ci.card.is_token:
                        continue
                    if len(active.base) < BASE_CAP:
                        out.append(Action(kind="move_card",
                                          payload={"iid": ci.iid, "direction": "field_to_base"}))
                    else:
                        for base_ci in active.base:
                            out.append(Action(
                                kind="move_card",
                                payload={
                                    "iid": ci.iid,
                                    "direction": "field_to_base",
                                    "replace_base_iid": base_ci.iid,
                                    "base_card_iid": base_ci.iid,
                                },
                            ))
            # Attack
            for ci in active.field:
                if self.can_attack(ci):
                    if self.legal_attack_targets(ci):
                        out.append(Action(kind="attack",
                                          payload={"attacker_iid": ci.iid}))
            out.append(Action(kind="end_turn"))
            return out
        return []

    def _find(self, region: list[CardInstance], iid: int) -> CardInstance:
        for ci in region:
            if ci.iid == iid:
                return ci
        raise IllegalActionError(f"no card iid={iid} in region")

    def apply(self, action: Action) -> None:
        payload = action.payload
        active = self.state.active
        if action.kind != "attack":
            self._record_observed_action(active, action)
        if action.kind == "play_to_base":
            self.play_to_base(self._find(active.hand, payload["iid"]),
                              payload.get("replace_base_iid"))
        elif action.kind == "place_colorless_mana":
            self.place_colorless_mana(payload.get("replace_base_iid"))
        elif action.kind == "skip_mana":
            if self.state.step is not Step.MANA:
                raise IllegalActionError("skip_mana only legal in MANA step")
            if len(active.base) < BASE_CAP:
                raise IllegalActionError("skip_mana only legal at base cap")
            self.advance_from_mana()
        elif action.kind == "play_card":
            self.play_card(
                self._find(active.hand, payload["iid"]),
                payment_base_iids=payload.get("payment_base_iids"),
                replace_field_iid=payload.get("replace_field_iid"),
            )
        elif action.kind == "move_card":
            ci = self._find(active.base + active.field, payload["iid"])
            self.move_card(
                ci,
                payload["direction"],
                payload.get("replace_base_iid"),
                payload.get("replace_field_iid"),
            )
        elif action.kind == "bless":
            self.bless(
                self._find(active.base, payload["mana_iid"]),
                self._find(active.field, payload["target_iid"]),
            )
        elif action.kind == "attack":
            atk = self._find(active.field, payload["attacker_iid"])
            # Sub-decisions: target now, then Flash, then blocker after Flash changes settle.
            policy = self.policy_for(active)
            targets = self.legal_attack_targets(atk)
            if not targets:
                raise IllegalActionError("no legal attack targets")
            target = policy.choose_attack_target(self, atk, targets)
            self._record_observed_action(active, action, attack_target_kind=getattr(target, "kind", None))
            self.declare_attack(atk, target)
            self.run_flash(triggered_by=("attack", atk, target))
            blocker_policy = self.policy_for(self.state.opponent)
            blockers = self.legal_blockers(atk)
            blocker_choices = self.required_blockers(atk, blockers) or blockers
            previous_blocker_context = getattr(self, "_blocker_selection_context", None)
            self._blocker_selection_context = {"attacker": atk, "target": target}
            try:
                blocker = blocker_policy.choose_blocker(self, atk, blocker_choices)
            finally:
                if previous_blocker_context is None:
                    if hasattr(self, "_blocker_selection_context"):
                        delattr(self, "_blocker_selection_context")
                else:
                    self._blocker_selection_context = previous_blocker_context
            if blocker is None and not self.can_decline_block(atk, blockers):
                blocker = self.forced_blocker(atk, blockers)
            self.resolve_attack_after_flash(atk, target, blocker)
        elif action.kind == "end_turn":
            self.end_turn()
        elif action.kind == "swap_mana_color":   # HR2 — Task 24
            from zz.house_rules import apply_swap_mana_color
            apply_swap_mana_color(self, payload["base_card_iid"], Color(payload["new_color"]))
        else:
            raise IllegalActionError(f"unknown action {action.kind!r}")

    def _record_observed_action(
            self,
            actor: Player,
            action: Action,
            *,
            attack_target_kind: Any | None = None,
    ) -> None:
        actor_side = self._side_name(actor)
        for observer in self.state.players:
            observer_side = self._side_name(observer)
            if observer_side == actor_side:
                continue
            profile = self.observed_action_profile_by_player_side.setdefault(observer_side, {})
            self._increment_observed_profile(profile, "opponent_action_count")
            action_kind = str(action.kind)
            self._increment_observed_profile(profile, f"opponent_{action_kind}_count")
            if self.state.turn <= 5:
                self._increment_observed_profile(profile, "opponent_early_action_count")
            if action.kind == "attack":
                if self.state.turn <= 5:
                    self._increment_observed_profile(profile, "opponent_early_attack_count")
                target_label = getattr(attack_target_kind, "value", attack_target_kind)
                if target_label:
                    self._increment_observed_profile(profile, f"opponent_attack_{target_label}_count")
            elif action.kind == "move_card":
                direction = str(action.payload.get("direction") or "")
                if direction:
                    self._increment_observed_profile(profile, f"opponent_move_{direction}_count")

    def _increment_observed_profile(self, profile: dict[str, int], key: str) -> None:
        profile[key] = int(profile.get(key, 0)) + 1

    def _side_name(self, player: Player) -> str:
        side = getattr(player, "side", "")
        return str(getattr(side, "name", side))

    # ---- Flash sub-state ---------------------------------------------

    def legal_flash_actions(self, player: Player) -> list[Action]:
        out = [Action(kind="flash_pass")]
        for ci in player.hand:
            if not self.can_use_card(player, ci):
                continue
            flash_condition = getattr(ci.card, "flash_timing_condition", None)
            if (ci.card.type is CardType.MAGIC and ci.card.flash_timing_ok
                    and "battle:cannot_activate_magic" not in player.flags
                    and (flash_condition is None or flash_condition(player, self.state, ci))
                    and self._can_pay(player, self.effective_cost(player, ci), ci)):
                out.append(Action(kind="play_card", payload={"iid": ci.iid}))
            elif (keyword_rules.is_flash_summonable(ci)
                  and self._can_pay(player, self.effective_cost(player, ci), ci)):
                if len(player.field) < FIELD_CAP:
                    out.append(Action(kind="play_card", payload={"iid": ci.iid}))
                else:
                    for field_ci in player.field:
                        out.append(Action(
                            kind="play_card",
                            payload={"iid": ci.iid, "replace_field_iid": field_ci.iid},
                        ))
        for ci in player.field:
            if (Keyword.REACTIVE in ci.keywords
                and not ci.rested
                and ci.card.flash_ability is not None):
                if (ci.card.flash_ability_condition is None
                    or ci.card.flash_ability_condition(ci, self.state)):
                    out.append(Action(kind="activate_flash_ability", payload={"iid": ci.iid}))
        return out

    def apply_flash_action(self, player: Player, action: Action, resolve_triggers: bool = True) -> str:
        """Apply one Flash choice for player. Returns 'pass' or 'action'."""
        if action.kind == "flash_pass":
            return "pass"
        if action.kind == "play_card":
            ci = self._find(player.hand, action.payload["iid"])
            if not self.can_use_card(player, ci):
                raise IllegalActionError("card-specific use condition is not met")
            if ci.card.type is CardType.MAGIC:
                flash_condition = getattr(ci.card, "flash_timing_condition", None)
                if (not ci.card.flash_timing_ok or "battle:cannot_activate_magic" in player.flags
                        or (flash_condition is not None and not flash_condition(player, self.state, ci))):
                    raise IllegalActionError("magic is not legal at flash timing")
            elif ci.card.type is not CardType.F_MINION:
                raise IllegalActionError("card is not playable at flash timing")
            effective_cost = self.effective_cost(player, ci)
            if not self._can_pay(player, effective_cost, ci):
                raise IllegalActionError("flash play cannot pay")
            if ci.card.type is CardType.F_MINION and not keyword_rules.is_flash_summonable(ci):
                raise IllegalActionError("field minion is not playable at flash timing")
            field_replacement = None
            if ci.card.type is CardType.F_MINION:
                field_replacement = self._field_replacement(player, action.payload.get("replace_field_iid"))
            elif action.payload.get("replace_field_iid") is not None:
                raise IllegalActionError("field replacement is only legal for field minions")
            original_cost = dict(ci.card.cost)
            self._pay(player, effective_cost,
                      payment_base_iids=action.payload.get("payment_base_iids"),
                      ci_being_paid_for=ci)
            from zz.pc02 import consume_cost_override

            consume_cost_override(player, ci)
            if "アルカナ" in ci.card.race_jp.split("|"):
                player.flags.add("turn:pc04_arcana_card_used")
            if field_replacement is not None:
                self._eject_field_card(player, field_replacement)
            player.hand.remove(ci)
            if ci.card.type is CardType.MAGIC:
                ctx = Context(controller=player, source=ci)
                frame = self._begin_magic_cast(ci, ctx)
                player.flags.add("cast_magic_this_turn")
                if self._card_color(ci.card) is Color.BLUE:
                    player.flags.add("cast_blue_magic_this_turn")
                self._resolve_magic_source(frame)
                frame.dispatching = False
                self._finish_magic_cast_if_ready(frame)
                if resolve_triggers:
                    self.triggers.resolve_all()
                if sum(original_cost.values()) >= 4:
                    player.flags.add("cast_cost_4_magic_this_turn")
            else:
                ci.area = AreaType.FIELD
                ci.summoning_sickness = not keyword_rules.enters_without_summoning_sickness(ci)
                player.field.append(ci)
                self._record_zone_move(ci, AreaType.HAND, AreaType.FIELD)
                self._record_summon(ci)
                self._emit_summon(player, ci)
                self.triggers.emit(TriggerTiming.ON_PLAY, Context(controller=player, source=ci))
                self.triggers.emit(EffectTiming.ON_CARD_USED, Context(controller=player, source=ci))
                if resolve_triggers:
                    self.triggers.resolve_all()
            return "action"
        if action.kind == "activate_flash_ability":
            ci = self._find(player.field, action.payload["iid"])
            self.rest_target(ci)
            ci.card.flash_ability(ci, self.state, Context(controller=player, source=ci))
            return "action"
        raise IllegalActionError(f"unknown flash action {action.kind!r}")

    def run_flash(self, triggered_by) -> None:
        """Drive the Flash priority loop. Exits after two consecutive passes."""
        priority = self._initial_flash_priority(triggered_by)
        passes = 0
        # Snapshot the "triggered_by" so flash abilities can reference attacker etc.
        previous_step = self.state.step
        had_flash_priority = hasattr(self, "_current_flash_priority")
        previous_flash_priority = getattr(self, "_current_flash_priority", None)
        self._flash_ctx = triggered_by
        self._set_step(Step.FLASH)
        try:
            while passes < 2:
                policy = self.policy_for(priority)
                self._current_flash_priority = priority
                action = policy.choose_flash(self, self.legal_flash_actions(priority))
                result = self.apply_flash_action(priority, action)
                if result == "pass":
                    passes += 1
                else:
                    passes = 0
                # Hand priority to the other player
                priority = self.state.opponent if priority is self.state.active else self.state.active
        finally:
            self._set_step(previous_step)
            self._flash_ctx = None
            if had_flash_priority:
                self._current_flash_priority = previous_flash_priority
            elif hasattr(self, "_current_flash_priority"):
                delattr(self, "_current_flash_priority")

    def _initial_flash_priority(self, triggered_by) -> Player:
        if isinstance(triggered_by, tuple) and triggered_by and triggered_by[0] == "attack":
            return self.state.opponent
        return self.state.active

    def _eligible_targets(
            self,
            player: Player,
            kind: str,
            filter_fn: Optional[Callable] = None,
            source: CardInstance | None = None,
    ) -> list:
        """Return legal candidates without asking a policy to choose one."""
        if kind == "enemy_minion":
            opp = self.state.opponent if player is self.state.active else self.state.active
            eligible = list(opp.field)
        elif kind == "any_minion":
            eligible = [ci for owner in self.state.players for ci in owner.field]
        elif kind == "enemy_minion_cost_at_most_4":
            opp = self.state.opponent if player is self.state.active else self.state.active
            eligible = [
                ci for ci in opp.field
                if sum(ci.card.cost.values()) <= 4
            ]
        elif kind == "enemy_minion_cost_at_most_3":
            opp = self.state.opponent if player is self.state.active else self.state.active
            eligible = [
                ci for ci in opp.field
                if sum(ci.card.cost.values()) <= 3
            ]
        elif kind == "enemy_minion_cost_at_least_6":
            opp = self.state.opponent if player is self.state.active else self.state.active
            eligible = [
                ci for ci in opp.field
                if sum(ci.card.cost.values()) >= 6
            ]
        elif kind == "ally_minion":
            eligible = list(player.field)
        elif kind in ("ally_base", "ally_mana"):
            eligible = list(player.base)
        elif kind == "enemy_base":
            opponent = self.state.players[1 - self.state.players.index(player)]
            eligible = [ci for ci in opponent.base if ci.card.type is CardType.F_MINION]
        elif kind == "ally_colorless_nonminion_mana":
            eligible = [ci for ci in player.base
                        if ci.card.type not in (CardType.F_MINION, CardType.B_MINION)
                        and self._mana_color_of(ci) is Color.COLORLESS]
        elif kind == "ally_colorless_mana_token":
            eligible = [
                ci for ci in player.base
                if ci.card.type is CardType.MANA_TOKEN and self._mana_color_of(ci) is Color.COLORLESS
            ]
        elif kind == "ally_minion_base":
            eligible = [
                ci for ci in player.base
                if self.can_move_base_minion_to_field(player, ci)
            ]
        elif kind == "other_ally_minion":
            eligible = [ci for ci in player.field if source is None or ci is not source]
        elif kind == "ally_minion_cost_at_most_4":
            eligible = [
                ci for ci in player.field
                if sum(ci.card.cost.values()) <= 4
            ]
        elif kind == "ally_force":
            eligible = [f for f in player.forces if not f.destroyed]
        elif kind == "any_force":
            eligible = [f for owner in self.state.players for f in owner.forces if not f.destroyed]
        elif kind == "owner_player_or_force":
            eligible = [player] + [f for f in player.forces if not f.destroyed]
        elif kind == "any_player":
            eligible = list(self.state.players)
        elif kind == "enemy_force":
            opp = self.state.opponent if player is self.state.active else self.state.active
            eligible = [f for f in opp.forces if not f.destroyed]
        elif kind == "enemy_minion_or_force":
            opp = self.state.opponent if player is self.state.active else self.state.active
            eligible = list(opp.field) + [f for f in opp.forces if not f.destroyed]
        elif kind == "any_minion_or_force":
            eligible = [
                target
                for owner in self.state.players
                for target in list(owner.field) + [f for f in owner.forces if not f.destroyed]
            ]
        elif kind == "ally_green_base_hand":
            eligible = [
                ci for ci in player.hand
                if ci.card.type is CardType.B_MINION and ci.card.mana_color is Color.GREEN
            ]
        elif kind == "hand_base_minion":
            eligible = [
                ci for ci in player.hand
                if ci.card.type is CardType.B_MINION
            ]
        elif kind == "trash_magic_cost_at_most_4":
            eligible = [
                ci for ci in player.trash
                if ci.card.type is CardType.MAGIC and sum(ci.card.cost.values()) <= 4
            ]
        elif kind == "trash_magic":
            eligible = [ci for ci in player.trash if ci.card.type is CardType.MAGIC]
        elif kind == "trash_card":
            eligible = list(player.trash)
        elif kind == "deck_base_minion":
            eligible = [
                ci for ci in player.deck
                if ci.card.type is CardType.B_MINION
            ]
        elif kind == "deck_minion":
            eligible = [
                ci for ci in player.deck
                if ci.card.type in (CardType.B_MINION, CardType.F_MINION)
            ]
        elif kind == "deck_base_or_field_minion":
            eligible = [
                ci for ci in player.deck
                if ci.card.type in (CardType.B_MINION, CardType.F_MINION)
            ]
        elif kind == "enemy_trash_field_minion":
            opponent = self.state.players[1 - self.state.players.index(player)]
            eligible = [ci for ci in opponent.trash if ci.card.type is CardType.F_MINION]
        elif kind == "trash_field_minion":
            eligible = [
                ci for ci in player.trash
                if ci.card.type is CardType.F_MINION
            ]
        elif kind in ("trash_minion", "ally_trash_minion"):
            eligible = [
                ci for ci in player.trash
                if ci.card.type in (CardType.B_MINION, CardType.F_MINION)
            ]
        elif kind == "hand_card":
            eligible = list(player.hand)
        elif kind == "hand_field_minion":
            eligible = [ci for ci in player.hand if ci.card.type is CardType.F_MINION]
        elif kind == "hand_field_minion_cost_at_most_2":
            eligible = [
                ci for ci in player.hand
                if ci.card.type is CardType.F_MINION and sum(ci.card.cost.values()) <= 2
            ]
        elif kind == "top_field_minion":
            eligible = [
                ci for ci in player.deck[:4]
                if ci.card.type is CardType.F_MINION
            ]
        elif kind == "top2_field_minion":
            eligible = [
                ci for ci in player.deck[:2]
                if ci.card.type is CardType.F_MINION
            ]
        elif kind == "top1_card":
            eligible = list(player.deck[:1])
        elif kind == "top2_card":
            eligible = list(player.deck[:2])
        elif kind == "top3_card":
            eligible = list(player.deck[:3])
        elif kind == "top4_card":
            eligible = list(player.deck[:4])
        elif kind == "top3_magic":
            eligible = [
                ci for ci in player.deck[:3]
                if ci.card.type is CardType.MAGIC
            ]
        elif kind == "deck_card":
            eligible = list(player.deck)
        elif kind == "deck_field_minion":
            eligible = [ci for ci in player.deck if ci.card.type is CardType.F_MINION and not ci.card.is_token]
        elif kind.startswith("top") and kind.endswith("_card") and kind[3:-5].isdigit():
            eligible = list(player.deck[:int(kind[3:-5])])
        elif kind == "outside_card":
            contract = getattr(self, "_effect_target_contract", None)
            if contract is None or contract[0] is not source:
                raise IllegalActionError("outside-card selection requires an effect contract")
            eligible = self.outside_card_choices(contract[1])
        elif kind == "enemy_minion_bp_at_most_500_or_opponent_player":
            opp = self.state.opponent if player is self.state.active else self.state.active
            eligible = [ci for ci in opp.field if self.effective_bp(ci) <= 500] + [opp]
        elif kind == "force_catalog":
            from zz.forces import ALL_FORCES
            eligible = list(ALL_FORCES.values())
        elif kind == "top3_field_minion":
            eligible = [
                ci for ci in player.deck[:3]
                if ci.card.type is CardType.F_MINION
            ]
        elif kind == "top3_card":
            eligible = list(player.deck[:3])
        else:
            eligible = []
        if filter_fn:
            eligible = [c for c in eligible if filter_fn(c)]
        if source is not None:
            eligible = [c for c in eligible if self._can_effect_select(source, c)]
        return eligible

    def select_target(self, player: Player, kind: str, min_n: int = 1, max_n: int = 1,
                       filter_fn: Optional[Callable] = None,
                       source: CardInstance | None = None, *,
                       all_targets: bool = False) -> list:
        """Find eligible targets and ask the player's policy for explicit selections."""
        contract = getattr(self, "_effect_target_contract", None)
        matches_contract = (contract is not None and source is contract[0]
                            and kind == contract[1].resolve_target_kind(source, self.state, contract[2]))
        if matches_contract:
            from zz.effects import effect_target_filter

            declared_filter = effect_target_filter(self, contract[1], source=source)
            callback_filter = filter_fn
            filter_fn = lambda target: declared_filter(target) and (
                callback_filter is None or callback_filter(target)
            )
        eligible = self._eligible_targets(
            player,
            kind,
            filter_fn=filter_fn,
            source=None if all_targets else source,
        )
        if all_targets:
            # A global effect does not select the individual cards it affects.
            return eligible
        # Declared effect targets resolve as far as possible. Costs and capacity
        # replacements use their own selection paths, not this effect contract.
        if matches_contract:
            min_n = min(min_n, len(eligible))
        policy = self.policy_for(player)
        previous_context = getattr(self, "_target_selection_context", None)
        self._target_selection_context = {"source": source}
        try:
            selected = policy.choose_target(self, kind, min_n, max_n, eligible)
            illegal_targets = [target for target in selected if target not in eligible]
            if illegal_targets:
                raise IllegalActionError(
                    f"policy selected an illegal effect target for {kind}: "
                    f"source iid={getattr(source, 'iid', None)}, "
                    f"target iids={[getattr(target, 'iid', None) for target in illegal_targets]}"
                )
            from zz.pc02 import on_targets_selected

            on_targets_selected(self, player, source, selected)
            if matches_contract:
                for target in selected:
                    if isinstance(target, CardInstance):
                        self.triggers.emit(EffectTiming.ON_EFFECT_TARGETED,
                                           Context(controller=contract[2].controller, source=source, target=target))
            return selected
        finally:
            if previous_context is None:
                if hasattr(self, "_target_selection_context"):
                    delattr(self, "_target_selection_context")
            else:
                self._target_selection_context = previous_context

    def _opponent_effect_target_protected(
            self,
            ci: CardInstance,
            *,
            source: CardInstance | None = None,
    ) -> bool:
        if f"opponent_effect_target_protection:{self.state.turn}:{ci.owner.side.name}" in ci.flags:
            return True
        if source is not None and source.owner is not ci.owner:
            return self.is_protected_from_card_effect(
                ci,
                source=source,
                operation="select",
                effect_controller=source.owner,
            )
        return any(
            self.is_protected_from_card_effect(
                ci,
                operation="select",
                effect_controller=opponent,
            )
            for opponent in self.state.players
            if opponent is not ci.owner
        )

    def _can_effect_select(
            self,
            source: CardInstance,
            target,
            *,
            source_area: AreaType | None = None,
            protection_operation: str | None = None,
            effect: EffectSpec | None = None,
            context: Context | None = None,
    ) -> bool:
        selection_source, captured_area = self._effect_selection_origin(source, effect=effect, context=context)
        if selection_source is None:
            return False
        if captured_area is not None or selection_source is not source:
            source_area = captured_area
        source = selection_source
        if not isinstance(target, CardInstance):
            from zz.pc02 import can_effect_select_non_card

            return can_effect_select_non_card(source, target, self.state)
        targetable = target.card.effect_targetable
        if targetable is not None and not targetable(target, source, self.state):
            return False
        if protection_operation and self.is_protected_from_card_effect(
            target,
            source=source,
            operation=protection_operation,
        ):
            return False
        from zz.pc01r import can_effect_select

        if not can_effect_select(source, target):
            return False
        from zz.pc02 import can_effect_select as pc02_can_effect_select

        if not pc02_can_effect_select(source, target, self.state):
            return False
        source_effect_area = source_area or source.area
        if (
            target.card.id == "colorless_09_02_01_00"
            and target.owner is not source.owner
            and (
                source.card.type is CardType.MAGIC
                or (
                    source.card.type in (CardType.B_MINION, CardType.F_MINION)
                    and source_effect_area is AreaType.FIELD
                )
            )
        ):
            return False
        if (
            source.card.type is CardType.MAGIC
            and target.owner is not source.owner
            and target.card.id in {"colorless_04_02_00_01", "white_02_02_00_00", "white_08_02_01_01"}
        ):
            return False
        if target.owner is not source.owner and self._opponent_effect_target_protected(target, source=source):
            return False
        selector_kind = ""
        is_field_minion_effect = source.card.type is CardType.F_MINION and source_effect_area is AreaType.FIELD
        is_base_minion_field_effect = source.card.type is CardType.B_MINION and source_effect_area is AreaType.FIELD
        if (is_field_minion_effect or is_base_minion_field_effect) and source.owner is not target.owner:
            selector_kind = "enemy_minion_effect"
        for kind, fn in self._passive_modifiers:
            if kind == "sphinx_selection_ward" and not fn(target, selector_kind, source):
                return False
        return True

    def effect_selection_source(
            self,
            source: CardInstance,
            *,
            effect: EffectSpec | None = None,
            context: Context | None = None,
    ) -> CardInstance | None:
        """A granted callback keeps its Mana carrier, but selects as its host."""
        return self._effect_selection_origin(source, effect=effect, context=context)[0]

    def _effect_selection_origin(
            self, source: CardInstance, *, effect: EffectSpec | None = None,
            context: Context | None = None,
    ) -> tuple[CardInstance | None, AreaType | None]:
        contract = getattr(self, "_effect_target_contract", None)
        if contract is not None and source is contract[0] and (effect is None or effect is contract[1]):
            effect = contract[1] if effect is None else effect
            context = contract[2] if context is None else context
        if context is not None and context.effect_carrier is source:
            return context.effect_source, context.effect_source_area
        if effect is None or not effect.params.get("granted_by_blessing"):
            return source, None
        if source.area is not AreaType.BLESSING:
            return None, None
        hosts = [
            host for player in self.state.players for host in player.field
            if host.area is AreaType.FIELD and source in host.blessings
        ]
        if len(hosts) > 1:
            raise RuntimeError(f"Blessing {source.iid} has multiple effect hosts")
        return (hosts[0], AreaType.FIELD) if hosts else (None, None)

    def capture_effect_context(self, source: CardInstance, effect: EffectSpec, ctx: Context) -> Context:
        origin, area = self._effect_selection_origin(source, effect=effect, context=ctx)
        if origin is None:
            raise RuntimeError(f"cannot capture detached granted effect from {source.iid}")
        if effect.params.get("announcement_group") and not hasattr(ctx, "_displayed_effect_groups"):
            ctx._displayed_effect_groups = set()
        captured = copy(ctx)
        captured.effect_carrier = source
        captured.effect_source = origin
        captured.effect_source_area = area or origin.area
        return captured

    @contextmanager
    def effect_target_context(self, source: CardInstance, effect: Any, ctx: Context):
        previous = getattr(self, "_effect_target_contract", None)
        self._effect_target_contract = (source, effect, ctx) if isinstance(effect, EffectSpec) else None
        try:
            yield
        finally:
            self._effect_target_contract = previous

    def is_protected_from_card_effect(
            self,
            target: CardInstance,
            *,
            source: CardInstance | None = None,
            operation: str,
            effect_controller: Player | None = None,
    ) -> bool:
        if not isinstance(target, CardInstance):
            return False
        if operation == "select":
            target_is_in_play = (
                target.area is AreaType.FIELD and target in target.owner.field
            ) or (
                target.area is AreaType.BASE and target in target.owner.base
            )
            if not target_is_in_play:
                return False
        elif target.area is not AreaType.FIELD or target not in target.owner.field:
            return False
        controller = effect_controller or (source.owner if isinstance(source, CardInstance) else None)
        if controller is None or controller is target.owner:
            return False
        if operation in {"select", "destroy"} and TEAM_ARMOR_FLAG in target.flags:
            return True
        for protector in target.owner.field:
            callback = protector.card.effect_protection
            if callback is not None and callback(protector, target, operation, self.state):
                return True
            if self._continuous_protector_blocks_select(protector, target, source, operation):
                return True
        for protector in target.blessings:
            callback = protector.card.effect_protection
            if callback is not None and callback(protector, target, operation, self.state):
                return True
            if self._continuous_protector_blocks_select(protector, target, source, operation):
                return True
        return False

    def _continuous_protector_blocks_select(
            self,
            protector: CardInstance,
            target: CardInstance,
            source: CardInstance | None,
            operation: str,
    ) -> bool:
        if (
            operation != "select"
            or not isinstance(source, CardInstance)
            or source.card.type is not CardType.MAGIC
        ):
            return False
        for effect in getattr(protector.card, "effects", ()):
            if (
                effect.timing is EffectTiming.CONTINUOUS
                and effect.params.get("protect_from_opponent_magic_select")
                and (effect.active_areas is None or protector.area in effect.active_areas)
                and (
                    effect.condition is None
                    or effect.condition(protector, self.state, Context(controller=target.owner, source=protector, target=target))
                )
            ):
                return True
        return False

    def should_duplicate_summon_effect(self, source: CardInstance) -> bool:
        if source.owner is not self.state.active:
            return False
        return any(
            ci.card.id == "colorless_05_02_01_05"
            and ci.owner is source.owner
            and ci.area is AreaType.FIELD
            for ci in source.owner.field
        )

    def deal_damage(self, target: CardInstance, amount: int, source) -> None:
        if amount <= 0:
            return
        target.dp_mod -= amount
        if target.dp <= 0:
            self._destroy(target, source=source)

    def discard_from_hand(self, player: Player, ci: CardInstance) -> None:
        if ci not in player.hand:
            return
        player.hand.remove(ci)
        self._reset_card_zone_state(ci)
        ci.area = AreaType.TRASH
        player.trash.append(ci)

        self._record_zone_move(ci, AreaType.HAND, AreaType.TRASH)

    def mill_deck(self, player: Player, amount: int, *, source: CardInstance) -> list[CardInstance]:
        milled = list(player.deck[:max(0, amount)])
        for card in milled:
            player.deck.remove(card)
            card.area = AreaType.TRASH
            player.trash.append(card)
            self._record_zone_move(card, AreaType.DECK, AreaType.TRASH)
        if milled:
            self.triggers.emit(
                EffectTiming.ON_DECK_DISCARD,
                Context(controller=player, source=source, target=milled),
            )
            self.triggers.resolve_all()
        return milled

    def banish_from_deck(self, owner: Player, cards: Iterable[CardInstance], *, source: CardInstance, effect_controller: Player) -> list[CardInstance]:
        selected = list(cards)
        if len({id(card) for card in selected}) != len(selected):
            raise IllegalActionError("duplicate cards selected for deck banishment")
        if any(card.owner is not owner or card not in owner.deck or card.area is not AreaType.DECK for card in selected):
            raise IllegalActionError("deck banishment requires cards in their owner's deck")
        for card in selected:
            owner.deck.remove(card)
            card.area = AreaType.REMOVED
            owner.removed.append(card)
            self._record_zone_move(card, AreaType.DECK, AreaType.REMOVED)
        return selected

    def discard_deck_matching(self, player: Player, *, source: CardInstance, predicate: Callable, shuffle: bool = False) -> list[CardInstance]:
        discarded = []
        for card in list(player.deck):
            if not predicate(card):
                continue
            player.deck.remove(card)
            card.area = AreaType.TRASH
            player.trash.append(card)
            self._record_zone_move(card, AreaType.DECK, AreaType.TRASH)
            discarded.append(card)
            self.triggers.emit(EffectTiming.ON_DECK_DISCARD, Context(controller=player, source=source, target=[card]))
        if shuffle:
            self.rng.shuffle(player.deck)
        if discarded:
            self.triggers.resolve_all()
        return discarded

    def return_to_hand(
            self,
            ci: CardInstance,
            *,
            source: CardInstance | None = None,
            effect_controller: Player | None = None,
    ) -> bool:
        if ci.area is not AreaType.FIELD:
            return False
        if self.is_protected_from_card_effect(
            ci,
            source=source,
            operation="return_to_hand",
            effect_controller=effect_controller,
        ):
            return False
        owner = ci.owner
        controller = effect_controller or (source.owner if source is not None else None)
        if (controller is not None and controller is not owner
                and any(e.params.get("pc03_return_to_deck_replacement")
                        for permanent in controller.field if permanent.area is AreaType.FIELD
                        for e in permanent.card.effects)):
            return self.return_to_deck(ci, source=source, to_bottom=True, effect_controller=controller)
        if ci.card.is_token:
            self._remove_token_from_game(ci)
            self._record_zone_move(ci, AreaType.FIELD, AreaType.REMOVED)
            return True
        if ci in owner.field:
            owner.field.remove(ci)
        self._return_blessings_to_base(ci)
        ci.rested = False
        ci.summoning_sickness = True
        self._reset_card_modifiers(ci)
        self.add_to_hand(owner, ci, from_area=AreaType.FIELD)
        if ci.card.type in (CardType.F_MINION, CardType.B_MINION):
            opponent = self.state.players[1 - self.state.players.index(owner)]
            opponent.flags.add("turn:ex02c_opponent_minion_returned_to_hand")
            self.schedule_turn_end_effect(
                opponent,
                lambda: opponent.flags.discard("turn:ex02c_opponent_minion_returned_to_hand"),
            )
            self.triggers.emit(
                EffectTiming.ON_RETURN_TO_HAND,
                Context(
                    controller=effect_controller or (source.owner if source is not None else owner),
                    source=source,
                    target=ci,
                ),
            )
            self._resolve_triggers_if_idle()
        return True

    def return_to_deck(
            self,
            ci: CardInstance,
            *,
            source: CardInstance | None = None,
            to_bottom: bool = True,
            effect_controller: Player | None = None,
    ) -> bool:
        if ci.area is not AreaType.FIELD or ci not in ci.owner.field:
            return False
        if self.is_protected_from_card_effect(
            ci,
            source=source,
            operation="return_to_deck",
            effect_controller=effect_controller,
        ):
            return False
        owner = ci.owner
        if ci.card.is_token:
            self._remove_token_from_game(ci)
            self._record_zone_move(ci, AreaType.FIELD, AreaType.REMOVED)
            return True
        owner.field.remove(ci)
        self._return_blessings_to_base(ci)
        self._reset_card_zone_state(ci)
        ci.area = AreaType.DECK
        if to_bottom:
            owner.deck.append(ci)
        else:
            owner.deck.insert(0, ci)
        self._record_zone_move(ci, AreaType.FIELD, AreaType.DECK)
        if ci.card.type in (CardType.F_MINION, CardType.B_MINION):
            self.triggers.emit(
                EffectTiming.ON_RETURN_TO_DECK,
                Context(controller=effect_controller or (source.owner if source else owner),
                        source=source, target=ci),
            )
            self._resolve_triggers_if_idle()
        return True

    def return_hand_card_to_deck_bottom(
            self,
            player: Player,
            ci: CardInstance,
            *,
            source: CardInstance,
    ) -> None:
        if not isinstance(source, CardInstance):
            raise TypeError("returning a hand card to the deck requires a card effect source")
        if ci.owner is not player or ci not in player.hand:
            raise IllegalActionError("card is not in its owner's hand")
        if ci.card.is_token:
            raise IllegalActionError("tokens cannot be returned to the deck")
        self._reset_card_zone_state(ci)
        player.hand.remove(ci)
        ci.area = AreaType.DECK
        player.deck.append(ci)
        self._record_zone_move(ci, AreaType.HAND, AreaType.DECK)

    def rest_target(self, target) -> None:
        if not hasattr(target, "rested") or target.rested:
            return
        contract = getattr(self, "_effect_target_contract", None)
        source = contract[0] if contract is not None else None
        if isinstance(target, CardInstance) and self.is_protected_from_card_effect(
                target, source=source, operation="rest"):
            return
        target.rested = True
        if isinstance(target, CardInstance) and target.card.type in (CardType.F_MINION, CardType.B_MINION):
            if target not in self._pending_rest_minions:
                self._pending_rest_minions.append(target)
            if self._effect_resolution_depth == 0:
                self._flush_pending_rest_events()
        elif isinstance(target, ForceInstance):
            if target not in self._pending_rest_forces:
                self._pending_rest_forces.append(target)
            if self._effect_resolution_depth == 0:
                self._flush_pending_rest_events()

    def prevent_next_refresh(self, target) -> None:
        owner = getattr(target, "owner", None)
        side = getattr(owner, "side", None)
        if side is None:
            return
        flags = getattr(target, "flags", None)
        if flags is None:
            flags = set()
            setattr(target, "flags", flags)
        flag = self._skip_refresh_flag(side)
        if isinstance(target, (CardInstance, ForceInstance)):
            self.apply_status_flag(target, flag, "debuff")
        else:
            flags.add(flag)

    def _refresh_rest_state(self, active: Player, target) -> None:
        flags = getattr(target, "flags", None)
        flag = self._skip_refresh_flag(active.side)
        if isinstance(flags, set) and flag in flags:
            flags.remove(flag)
            return
        self.refresh_target(target)

    def _minion_activation_lock_flag(self, player: Player) -> str:
        return f"turn:zz03c_minions_cannot_activate:{self.state.turn}:{player.side.name}"

    def _opponent_refresh_lock_source(self, target: Any) -> CardInstance | None:
        if (not isinstance(target, CardInstance) or target.area is not AreaType.FIELD
                or target.card.type not in (CardType.F_MINION, CardType.B_MINION)):
            return None
        for owner in self.state.players:
            if owner is target.owner:
                continue
            for source in owner.field:
                if source.area is not AreaType.FIELD:
                    continue
                for effect in source.card.effects:
                    if (
                        effect.timing is EffectTiming.CONTINUOUS
                        and effect.params.get("lock_opponent_minion_refresh")
                        and (effect.active_areas is None or source.area in effect.active_areas)
                        and (
                            effect.condition is None
                            or effect.condition(
                                source,
                                self.state,
                                Context(controller=source.owner, source=source, target=target),
                            )
                        )
                    ):
                        return source
        return None

    def _minion_activation_locked(self, target: Any) -> bool:
        if isinstance(target, ForceInstance):
            return self._standby_activation_lock_until_turn(target) is not None
        if (not isinstance(target, CardInstance) or target.area is not AreaType.FIELD
                or target.card.type not in (CardType.F_MINION, CardType.B_MINION)):
            return False
        if (
            self._minion_activation_lock_flag(target.owner) in target.owner.flags
            or self._standby_activation_lock_until_turn(target) is not None
        ):
            return True
        for owner in self.state.players:
            for source in owner.field:
                if source.area is not AreaType.FIELD:
                    continue
                for effect in source.card.effects:
                    if (
                        effect.timing is EffectTiming.CONTINUOUS
                        and effect.params.get("lock_opponent_minion_refresh")
                        and (effect.active_areas is None or source.area in effect.active_areas)
                        and source.owner is not target.owner
                        and (
                            effect.condition is None
                            or effect.condition(
                                source,
                                self.state,
                                Context(controller=source.owner, source=source, target=target),
                            )
                        )
                    ):
                        return True
        return False

    def _standby_activation_lock_flag(self, player: Player) -> str:
        return f"cannot_activate_until_standby_end:{player.side.name}"

    def _standby_activation_deadline_prefix(self, player: Player) -> str:
        return f"cannot_activate_until_standby_end_turn:{player.side.name}:"

    def _standby_activation_lock_until_turn(self, target: CardInstance | ForceInstance) -> int | None:
        matched: list[int] = []
        for player in self.state.players:
            if self._standby_activation_lock_flag(player) not in target.flags:
                continue
            prefix = self._standby_activation_deadline_prefix(player)
            deadlines = [flag.removeprefix(prefix) for flag in target.flags if flag.startswith(prefix)]
            if len(deadlines) != 1:
                raise RuntimeError(f"Target {target!r} requires exactly one Standby activation deadline")
            until_turn = int(deadlines[0])
            if until_turn < 1:
                raise ValueError(f"Target {target!r} has invalid Standby activation deadline {until_turn}")
            matched.append(until_turn)
        return max(matched) if matched else None

    def prevent_activation_until_next_standby_end(
            self,
            target: CardInstance | ForceInstance,
            *,
            until_player: Player | None = None,
    ) -> None:
        if isinstance(target, ForceInstance):
            if target not in target.owner.forces or target.destroyed:
                raise IllegalActionError("Standby activation restriction requires a live Force")
        elif (not isinstance(target, CardInstance) or target.area is not AreaType.FIELD
              or target not in target.owner.field
              or target.card.type not in (CardType.F_MINION, CardType.B_MINION)):
            raise IllegalActionError("Standby activation restriction requires a Field Minion or Force")
        # state.turn counts complete P1/P2 rounds. An owner's current turn has
        # already started, so its next Standby always belongs to the next round.
        holder = until_player or target.owner
        holder_idx = self.state.players.index(holder)
        until_turn = self.state.turn + int(holder_idx <= self.state.active_idx)
        previous_until_turn = self._standby_activation_lock_until_turn(target)
        prefix = self._standby_activation_deadline_prefix(holder)
        existing_holder_deadlines = [int(flag.removeprefix(prefix)) for flag in target.flags if flag.startswith(prefix)]
        if existing_holder_deadlines:
            until_turn = max(until_turn, max(existing_holder_deadlines))
        target.flags = {flag for flag in target.flags if not flag.startswith(prefix)}
        target.flags.add(self._standby_activation_lock_flag(holder))
        target.flags.add(f"{prefix}{until_turn}")
        if until_turn != previous_until_turn:
            self.record_status_applied(target, "debuff")

    def _skip_refresh_flag(self, side: Side) -> str:
        return f"skip_refresh:{side.name}"

    def destroy_target(self, target, source) -> None:
        if isinstance(target, CardInstance):
            if self.is_protected_from_card_effect(
                target,
                source=source if isinstance(source, CardInstance) else None,
                operation="destroy",
            ):
                return
            self._destroy(target, source=source)
        elif isinstance(target, ForceInstance):
            self._destroy_force(target, source=source)

    def banish_target(
            self,
            target: CardInstance,
            source: CardInstance | None = None,
            *,
            effect_controller: Player | None = None,
    ) -> bool:
        if target.area is not AreaType.FIELD or target not in target.owner.field:
            return False
        if self.is_protected_from_card_effect(
            target,
            source=source,
            operation="banish",
            effect_controller=effect_controller,
        ):
            return False
        if target.card.is_token:
            self._remove_token_from_game(target)
            self._record_zone_move(target, AreaType.FIELD, AreaType.REMOVED)
            return True
        target.owner.field.remove(target)
        self._return_blessings_to_base(target)
        self._reset_card_zone_state(target)
        target.area = AreaType.REMOVED
        target.owner.removed.append(target)
        self._record_zone_move(target, AreaType.FIELD, AreaType.REMOVED)
        return True

    def _resolve_source_triggers(self, ci: CardInstance, timing: TriggerTiming, ctx: Context) -> None:
        for trig in ci.card.triggers:
            if trig.when is not timing:
                continue
            if trig.condition and not trig.condition(ci, self.state, ctx):
                continue
            self._record_effect_event(ci, trig)
            self._run_effect_callback(trig.fn, ci, self.state, ctx)

    def _resolve_source_effects(self, ci: CardInstance, timing: EffectTiming, ctx: Context) -> None:
        for index, effect in enumerate(ci.card.effects):
            if effect.timing is not timing:
                continue
            if self.is_summon_effect_suppressed(ci, timing, effect):
                continue
            if isinstance(effect, EffectSpec) and effect_once_per_turn_used(effect, ci):
                continue
            if effect.condition and not effect.condition(ci, self.state, ctx):
                continue
            if self.defer_source_effect_choice is not None:
                with self.effect_target_context(ci, effect, ctx):
                    choice_result = self.defer_source_effect_choice(ci, effect, ctx)
                if choice_result is None or choice_result:
                    next_index = index if choice_result is None else index + 1
                    self.triggers.enqueue_source_effects(ci, timing, ctx, ci.card.effects[next_index:],
                                                        after_pending=choice_result is None)
                    break
            self._record_effect_event(ci, effect, ctx)
            self._run_pre_target_effect(effect, ci, ctx)
            self._run_effect_callback(effect.fn, ci, self.state, ctx, effect=effect)

    # ---- Force lifecycle ---------------------------------------------

    def eligible_force_base_choices(self, player: Player) -> list[CardInstance]:
        return [ci for ci in player.deck if ci.card.type is CardType.B_MINION]

    def choose_base_replacement_iid(self, player: Player) -> int:
        selected = self.policy_for(player).choose_target(
            self,
            "ally_base",
            1,
            1,
            list(player.base),
        )
        if not selected:
            raise IllegalActionError(f"base cap {BASE_CAP} reached; choose a replacement")
        return selected[0].iid

    def handle_force_destroy_base_search(self, fi: ForceInstance) -> None:
        if self.defer_force_base_choice(fi.owner) and self.eligible_force_base_choices(fi.owner):
            if fi not in self.pending_force_base_choices:
                self.pending_force_base_choices.append(fi)
            return
        replace_base_iid = None
        if self.eligible_force_base_choices(fi.owner) and len(fi.owner.base) >= BASE_CAP:
            replace_base_iid = self.choose_base_replacement_iid(fi.owner)
        self.resolve_force_base_choice(fi, None, replace_base_iid)

    def resolve_force_base_choice(
            self,
            fi: ForceInstance,
            card_iid: int | None,
            replace_base_iid: int | None = None,
    ) -> CardInstance | None:
        owner = fi.owner
        chosen = None
        if card_iid is None:
            choices = self.eligible_force_base_choices(owner)
            chosen = choices[0] if choices else None
        else:
            for ci in owner.deck:
                if ci.iid == card_iid:
                    chosen = ci
                    break
            if chosen is None:
                raise IllegalActionError("chosen force base card is not in deck")
            if chosen.card.type is not CardType.B_MINION:
                raise IllegalActionError("force base choice must be a B-Minion")
        if chosen is not None:
            self._make_base_space(owner, replace_base_iid)
            owner.deck.remove(chosen)
            chosen.area = AreaType.BASE
            chosen.rested = False
            owner.base.append(chosen)
            self._record_mana_placement(chosen)
        if fi in self.pending_force_base_choices:
            self.pending_force_base_choices.remove(fi)
        self.rng.shuffle(owner.deck)
        self.draw(owner, 1)
        return chosen

    def install_forces(self, player: Player, force_instances: list[ForceInstance]) -> None:
        player.forces = force_instances
        total_force_hp = sum(fi.force.initial_life for fi in force_instances)
        player.life = max(4, 12 - total_force_hp)
        for fi in force_instances:
            if fi.force.passive is not None:
                fi.force.passive(fi, self)

    @staticmethod
    def player_selected_force(player: Player, force_id: str) -> bool:
        return any(fi.force.id == force_id for fi in player.forces)

    @staticmethod
    def destroyed_forces_count(player: Player) -> int:
        return sum(1 for fi in player.forces if fi.destroyed)

    def _player_damage_marker(self) -> str:
        return f"turn:player_damaged:{self.state.turn}:{self.state.active_idx}"

    def player_was_damaged_this_turn(self, player: Player) -> bool:
        return self._player_damage_marker() in player.flags

    def grant_force_ability(self, source: CardInstance, force_id: str) -> None:
        from zz.forces import ALL_FORCES

        if source.area is not AreaType.FIELD or source not in source.owner.field:
            raise IllegalActionError("force ability can only be granted to a field minion")
        if force_id not in ALL_FORCES:
            raise IllegalActionError(f"unknown force ability: {force_id}")
        marker = f"granted_force_ability:{force_id}"
        newly_granted = marker not in source.flags
        self._remove_granted_force_ability(source)
        source.flags = {
            flag for flag in source.flags
            if not flag.startswith("granted_force_ability:")
        }
        source.flags.add(marker)
        self._register_granted_force_ability(source, force_id)
        if newly_granted:
            self.record_status_applied(source, "buff")

    def _remove_granted_force_ability(self, source: CardInstance) -> None:
        self._passive_modifiers = [
            (kind, fn) for kind, fn in self._passive_modifiers
            if getattr(fn, "_granted_force_source_iid", None) != source.iid
        ]

    def _register_granted_force_ability(self, source: CardInstance, force_id: str) -> None:
        from zz.forces import ALL_FORCES

        force = ALL_FORCES[force_id]
        if force.passive is None:
            raise IllegalActionError(f"force has no unique passive ability: {force_id}")
        proxy = _GrantedForceAbilitySource(source, force)
        start = len(self._passive_modifiers)
        force.passive(proxy, self)
        for _, fn in self._passive_modifiers[start:]:
            fn._granted_force_source_iid = source.iid

    def rebind_passive_modifiers(self) -> None:
        self._passive_modifiers = []
        for player in self.state.players:
            for fi in player.forces:
                if fi.force.passive is not None:
                    fi.force.passive(fi, self)
            for source in player.field:
                for flag in source.flags:
                    if flag.startswith("granted_force_ability:"):
                        self._register_granted_force_ability(source, flag.split(":", 1)[1])

    def _stat_bonus_effects(self, ci: CardInstance) -> list[dict[str, Any]]:
        """One source of truth for continuous stats and their public details."""
        from zz.pc02 import blessing_stat_aura

        effects: list[dict[str, Any]] = []

        def add(kind: str, bp_delta: int, dp_delta: int, *, source: CardInstance | None = None, **metadata: Any) -> None:
            if not bp_delta and not dp_delta:
                return
            if source is not None:
                metadata.update(sourceType="card", sourceCardId=source.card.id, sourceCardIid=source.iid, sourceName=source.card.name_jp)
            effects.append({"kind": kind, "bpDelta": bp_delta, "dpDelta": dp_delta, **metadata})

        for mana in ci.blessings:
            add("blessing_stats", mana.card.bp + getattr(mana.card, "boost_bp", 0),
                mana.card.dp + getattr(mana.card, "boost_dp", 0), source=mana)
        if ci.area is AreaType.FIELD:
            for kind, fn in self._passive_modifiers:
                if kind == "force_passive":
                    b, d = fn(ci, self.state)
                    force = self._force_for_passive(fn)
                    add("force_passive", b, d, sourceType="force",
                        sourceForceId=None if force is None else force.force.id,
                        sourceName="Force passive" if force is None else force.force.name_jp)
            for modifier in self._turn_stat_modifiers:
                if self._turn_stat_modifier_matches(ci, modifier):
                    add("turn_stat_aura", int(modifier.get("bp_delta") or 0), int(modifier.get("dp_delta") or 0),
                        sourceType="card", sourceCardId=modifier.get("source_card_id"),
                        sourceName=modifier.get("source_name") or "Turn stat modifier")
        for player in self.state.players:
            for host in player.field:
                for mana in host.blessings:
                    b, d = blessing_stat_aura(host, ci, self.state, blessing=mana)
                    add("blessing_aura", b, d, source=mana, sourceHostIid=host.iid)
            aura_sources = list(player.field)
            if ci.area is AreaType.FIELD:
                aura_sources.extend(
                    source for source in player.base
                    if source.card.type is CardType.B_MINION
                )
            for source in aura_sources:
                if source.area not in (AreaType.FIELD, AreaType.BASE):
                    raise IllegalActionError(
                        f"aura source {source.card.id} is outside a supported zone: {source.area}"
                    )
                for aura in (source.card.aura, source.card.stat_aura):
                    if aura is None:
                        continue
                    b, d = aura(source, ci, self.state)
                    add("card_aura", b, d, source=source)
        return effects

    def _bp_dp_bonus_for(self, ci: CardInstance) -> tuple[int, int]:
        effects = self._stat_bonus_effects(ci)
        return sum(effect["bpDelta"] for effect in effects), sum(effect["dpDelta"] for effect in effects)

    def _turn_stat_modifier_matches(self, ci: CardInstance, modifier: dict[str, Any]) -> bool:
        if ci.area is not AreaType.FIELD:
            return False
        controller_idx = modifier.get("controller_idx")
        if not isinstance(controller_idx, int) or controller_idx < 0 or controller_idx >= len(self.state.players):
            return False
        controller = self.state.players[controller_idx]
        target_kind = modifier.get("target_kind")
        if target_kind == "enemy_minion" and ci.owner is controller:
            return False
        if target_kind == "ally_minion" and ci.owner is not controller:
            return False
        if target_kind not in {"enemy_minion", "ally_minion", "any_minion"}:
            return False
        card = ci.card
        total_cost = sum(card.cost.values())
        max_cost = modifier.get("max_cost")
        min_cost = modifier.get("min_cost")
        if max_cost is not None and total_cost > int(max_cost):
            return False
        if min_cost is not None and total_cost < int(min_cost):
            return False
        max_bp = modifier.get("max_bp")
        max_dp = modifier.get("max_dp")
        if max_bp is not None:
            raw_bp = card.bp + ci.bp_mod + ci.permanent_bp_mod
            if raw_bp > int(max_bp):
                return False
        if max_dp is not None:
            raw_dp = card.dp + ci.dp_mod + ci.permanent_dp_mod
            if raw_dp > int(max_dp):
                return False
        wanted_color = modifier.get("color")
        if wanted_color is not None and self._card_color(card) is not wanted_color:
            return False
        return True

    def _card_color(self, card: Card) -> Color:
        return card_color(card)

    def _color_value(self, color: Color | str | None) -> Color | None:
        if color is None or isinstance(color, Color):
            return color
        if color in Color.__members__:
            return Color[color]
        return Color(color)

    def effective_bp(self, ci: CardInstance) -> int:
        bonus_bp, _ = self._bp_dp_bonus_for(ci)
        raw_bp = ci.card.bp + ci.bp_mod + ci.permanent_bp_mod + ci.battle_bp_mod
        return max(0, raw_bp + bonus_bp)

    def effective_dp(self, ci: CardInstance) -> int:
        _, bonus_dp = self._bp_dp_bonus_for(ci)
        raw_dp = ci.card.dp + ci.dp_mod + ci.permanent_dp_mod + ci.battle_dp_mod
        return max(0, raw_dp + bonus_dp)

    def _fire_turn_start_hooks(self) -> None:
        active = self.state.active
        next_lock_flag = "pending_next_turn:movement_locked"
        turn_lock_flag = "turn:player_movement_locked"
        if next_lock_flag in active.flags:
            active.flags.discard(next_lock_flag)
            active.flags.add(turn_lock_flag)
        self._morph_redirects.clear()
        for kind, fn in self._passive_modifiers:
            if kind == "turn_start_hook":
                fn()

    def _fire_turn_end_hooks(self) -> None:
        for kind, fn in self._passive_modifiers:
            if kind == "turn_end_hook":
                fn()
        pending = self._delayed_turn_end_effects
        self._delayed_turn_end_effects = []
        active = self.state.active
        for player, fn in pending:
            if player is active:
                fn()
            else:
                self._delayed_turn_end_effects.append((player, fn))

    def schedule_turn_end_effect(self, player: Player, fn: Callable[[], None]) -> None:
        self._delayed_turn_end_effects.append((player, fn))

    def _fire_siren_mana_hooks(self, event_kind: str, ci: CardInstance) -> None:
        for kind, fn in list(self._passive_modifiers):
            if kind == "siren_mana_hook":
                fn(event_kind, ci, self.state)

    def _force_reduced_player_damage(self, player: Player, amount: int, source, damage_kind: str) -> int:
        source_kind = damage_kind if (
            damage_kind == "minion_dp"
            and isinstance(source, CardInstance)
            and source.owner is not player
            and source.card.type in (CardType.F_MINION, CardType.B_MINION)
        ) else ""
        for kind, fn in self._passive_modifiers:
            if kind == "player_dmg_reduce_from_minion":
                amount = fn(amount, source_kind, player, source)
        for owner in self.state.players:
            for reducer_source in owner.field:
                reducer = reducer_source.card.life_damage_reducer
                if reducer is not None:
                    amount = reducer(reducer_source, player, amount, source, damage_kind, self.state)
                    amount = max(0, amount)
        return amount
