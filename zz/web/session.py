from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from zz.ai import PassOnlyPolicy
from zz.codeman_memory import CodemanMemoryStore
from zz.decks import (
    DECKCODE0_GREEN_FORCES,
    DECKCODE0_YELLOW_FORCES,
    DEMETE_GREEN_RECIPE,
    KANATANA_YELLOW_RECIPE,
    build_deck,
    validate_forces,
)
from zz.engine import BASE_CAP, FIELD_CAP, Engine, GameOver, IllegalActionError, LIFE_CAP
from zz.effects import EffectSpec, EffectTiming, TIMING_LABELS, effect_target_filter
from zz.enums import AreaType, AttackTargetKind, CardType, Color, Keyword, Side, Step, TriggerTiming
from zz.forces import ALL_FORCES, Force
from zz.keyword_rules import cooperation_requirement
from zz.model import Action, AttackTarget, Card, CardInstance, Context, ForceInstance, GameState, Player
from zz.web.assets import AssetIndex
from zz.web.profiles import normalize_profile, profile_dto
from zz.web.settings_store import normalize_ai_difficulty
from zz.web.localization import card_japanese_ability, card_translation
from zz.web.serialize import _first, serialize_card, serialize_force, serialize_state


USER_CONTROLLED_MODES = {"human-vs-ai", "god", "debug-card-lab"}


TARGETED_CARD_KINDS = {}

TARGETED_ATTACK_CARD_KINDS = {}

TARGETED_CARD_COUNTS = {}

LOOK_WINDOW_SIZES = {
    "pc02_fossil_dragon": 3,
    "top3_magic": 3,
    "top3_card": 3,
    "top7_card": 7,
}

MANA_COLOR_CHOICES = [
    Color.RED,
    Color.YELLOW,
    Color.WHITE,
    Color.GREEN,
    Color.BLUE,
    Color.PURPLE,
]


def _resolve_battle_policy(kind: str, **kwargs: Any) -> Any:
    from zz.ai_registry import resolve_battle_policy

    return resolve_battle_policy(kind, **kwargs)


def _local_game_deep_policy(seed: int) -> Any:
    from zz.ai_runtime_stack import current_tree_baseline_runtime_weights

    return _resolve_battle_policy(
        "deep",
        seed=seed,
        runtime_prior_weights=current_tree_baseline_runtime_weights(),
    ).policy

class _QueuedHumanPolicy:
    def __init__(self):
        self._targets: list[Any] = []

    def queue_targets(self, targets: list[Any]) -> None:
        self._targets = list(targets)

    def choose(self, engine: Engine) -> Action:
        legal = engine.legal_actions()
        return legal[-1]

    def choose_flash(self, engine: Engine, legal: list[Action]) -> Action:
        return Action(kind="flash_pass")

    def choose_blocker(self, engine: Engine, attacker, blockers: list):
        return None

    def choose_attack_target(self, engine: Engine, attacker, targets: list[AttackTarget]) -> AttackTarget:
        return targets[0]

    def choose_target(self, engine: Engine, kind: str, min_n: int, max_n: int, eligible: list) -> list:
        if not self._targets or max_n <= 0:
            return []
        selected = []
        for target in self._targets:
            if target in eligible and not any(target is item for item in selected):
                selected.append(target)
                if len(selected) == max_n:
                    break
        # One card can be selected in two different steps, e.g. a Minion is
        # copied and then chosen as the Field replacement. Consume one queued
        # occurrence per choice rather than discarding both occurrences.
        for target in selected:
            index = next(i for i, queued in enumerate(self._targets) if queued is target)
            del self._targets[index]
        return selected

    def choose_mulligan(self, engine: Engine, player) -> list[CardInstance]:
        return []


@dataclass
class _AttackFlow:
    attacker: CardInstance
    target: AttackTarget
    priority: Player
    passes: int = 0
    blocker: CardInstance | None = None


class GameSession:
    def __init__(self, seed: int = 0, mode: str = "human-vs-ai",
                 asset_root: str | None = None, first_player: str = "human",
                 human_side: str = "P1",
                 player_recipe: dict[str, int] | None = None,
                 player_force_ids: list[str] | None = None,
                 opponent_recipe: dict[str, int] | None = None,
                 opponent_force_ids: list[str] | None = None,
                 player_profile: dict[str, Any] | None = None,
                 opponent_profile: dict[str, Any] | None = None,
                 opponent_ai_difficulty: str = "deep",
                 ai_data_root: str | None = None,
                 challenge_metadata: dict[str, Any] | None = None,
                 simultaneous_opening_mulligan: bool = False):
        if mode not in {"human-vs-ai", "ai-vs-ai", "god", "debug-card-lab"}:
            raise ValueError(f"unsupported mode {mode!r}")
        self.seed = seed
        self.mode = mode
        self.simultaneous_opening_mulligan = bool(simultaneous_opening_mulligan)
        self.asset_index = AssetIndex(asset_root)
        self.rng = random.Random(seed)
        self.human_policy = _QueuedHumanPolicy()
        self.human_side = "P2" if str(human_side or "").upper() == "P2" else "P1"
        self.opponent_ai_difficulty = normalize_ai_difficulty(opponent_ai_difficulty)
        self.codeman_memory_store = CodemanMemoryStore(ai_data_root)
        self._codeman_memory_recorded = False
        self._ai_challenge_recorded = False
        self.challenge_metadata = dict(challenge_metadata or {})
        self._player_profile = normalize_profile(player_profile)
        self._opponent_profile = normalize_profile(opponent_profile)
        self.ai_policies = []
        if mode in {"human-vs-ai", "ai-vs-ai"}:
            opponent_policy = (
                self._policy_for_player_profile(
                    self._opponent_profile,
                    seed=seed + 2,
                    default_kind="deep",
                )
                if mode == "ai-vs-ai"
                else self._policy_for_opponent_profile(
                    self._opponent_profile,
                    seed=seed + 2,
                )
            )
            self.ai_policies = [
                self._policy_for_player_profile(
                    self._player_profile,
                    seed=seed + 1,
                    default_kind="deep",
                ),
                opponent_policy,
            ]
        self.prompt: dict | None = None
        self._options: dict[str, Any] = {}
        self._pending_mulligans: dict[str, dict[str, Any]] = {}
        self._prompt_counter = 0
        self._log: list[str] = []
        self._log_events: list[dict[str, Any]] = []
        self._codeman_trace_events: list[dict[str, Any]] = []
        self._codeman_trace_snapshots: list[dict[str, Any]] = []
        self._public_reveals: list[dict[str, Any]] = []
        self._animation_events: list[dict[str, Any]] = []
        self._status_animation_id = 0
        self._visual_snapshot: dict[str, Any] | None = None
        self._game_over: dict | None = None
        self._attack: _AttackFlow | None = None
        self._pending_effect: dict[str, Any] | None = None
        self._prompted_trigger_resolution: tuple[CardInstance, EffectSpec] | None = None
        self._prompted_source_effect_resolution: tuple[CardInstance, EffectSpec] | None = None
        self.debug_control_both = False
        self._player_recipe = player_recipe
        self._player_force_ids = player_force_ids
        self._opponent_recipe = opponent_recipe
        self._opponent_force_ids = opponent_force_ids
        self._build_game(first_player=first_player)
        self._refresh_visual_snapshot()
        self._codeman_trace_snapshots.append(self._codeman_trace_snapshot(label="initial"))

    @property
    def human(self) -> Player | None:
        if self.mode == "ai-vs-ai":
            return None
        if self.mode == "human-vs-ai" and self.human_side == "P2":
            return self.engine.state.players[1]
        return self.engine.state.players[0]

    def _is_user_controlled(self, player: Player) -> bool:
        if self.debug_control_both:
            return True
        if self.mode == "god":
            return True
        if self.mode == "debug-card-lab":
            return player is self.engine.state.players[0]
        return self.mode == "human-vs-ai" and player is self.human

    def _policy_for_player_profile(self, profile: dict[str, Any], *, seed: int, default_kind: str) -> Any:
        codeman_id = profile.get("codemanId") if isinstance(profile, dict) else None
        if codeman_id:
            return _resolve_battle_policy(
                "codeman",
                seed=seed,
                codeman_id=str(codeman_id),
                data_root=self.codeman_memory_store.root,
            ).policy
        return self._policy_for_difficulty(default_kind, seed=seed)

    def _policy_for_opponent_profile(self, profile: dict[str, Any], *, seed: int) -> Any:
        codeman_id = profile.get("codemanId") if isinstance(profile, dict) else None
        if self.opponent_ai_difficulty == "deep" and codeman_id:
            return _resolve_battle_policy(
                "codeman",
                seed=seed,
                codeman_id=str(codeman_id),
                data_root=self.codeman_memory_store.root,
            ).policy
        return self._policy_for_difficulty(self.opponent_ai_difficulty, seed=seed)

    def _policy_for_difficulty(self, kind: str, *, seed: int) -> Any:
        resolved = normalize_ai_difficulty(kind)
        if resolved == "deep":
            return _local_game_deep_policy(seed)
        return _resolve_battle_policy(
            resolved,
            seed=seed,
            runtime_prior_weights=self._runtime_weights_for_difficulty(resolved),
        ).policy

    @staticmethod
    def _runtime_weights_for_difficulty(kind: str) -> dict[str, Any] | None:
        if str(kind or "").lower() != "deep":
            return None
        from zz.ai_runtime_stack import current_tree_baseline_runtime_weights

        return current_tree_baseline_runtime_weights()

    def _build_game(self, first_player: str) -> None:
        p1_first, dice_event = self._resolve_first_player(first_player)
        if self.mode == "human-vs-ai":
            p1_name, p2_name = ("AI", "You") if self.human_side == "P2" else ("You", "AI")
        elif self.mode == "debug-card-lab":
            p1_name, p2_name = "Debug", "Pass Bot"
        elif self.mode == "god":
            p1_name, p2_name = "Player 1", "Player 2"
        else:
            p1_name, p2_name = "AI 1", "AI 2"
        p1 = Player(name=p1_name, side=Side.P1, is_first_player=p1_first)
        p2 = Player(name=p2_name, side=Side.P2, is_first_player=not p1_first)
        if self.mode == "human-vs-ai" and self.human_side == "P2":
            p1.profile = profile_dto(self._opponent_profile, self.asset_index)
            p2.profile = profile_dto(self._player_profile, self.asset_index)
        else:
            p1.profile = profile_dto(self._player_profile, self.asset_index)
            p2.profile = profile_dto(self._opponent_profile, self.asset_index)
        state = GameState(players=[p1, p2], active_idx=0 if p1_first else 1)
        self.engine = Engine(state, rng=self.rng)
        state.engine = self.engine
        self.engine.defer_force_base_choice = self._is_user_controlled
        self.engine.defer_blessing_base_choice = self._is_user_controlled
        self.engine.defer_trigger_choice = self._defer_trigger_choice
        self.engine.defer_source_effect_choice = self._defer_source_effect_choice
        self.engine.standby_resolution_pending = self._phase_resolution_pending
        player_specs = (
            (
                p1,
                self._opponent_recipe or DEMETE_GREEN_RECIPE,
                self._opponent_force_ids or DECKCODE0_GREEN_FORCES,
            ),
            (
                p2,
                self._player_recipe or KANATANA_YELLOW_RECIPE,
                self._player_force_ids or DECKCODE0_YELLOW_FORCES,
            ),
        ) if self.mode == "human-vs-ai" and self.human_side == "P2" else (
            (
                p1,
                self._player_recipe or KANATANA_YELLOW_RECIPE,
                self._player_force_ids or DECKCODE0_YELLOW_FORCES,
            ),
            (
                p2,
                self._opponent_recipe or DEMETE_GREEN_RECIPE,
                self._opponent_force_ids or DECKCODE0_GREEN_FORCES,
            ),
        )
        self._advice_policies: dict[int, Any] = {}
        self._last_advice: dict[str, Any] | None = None
        self._starting_decks = [(dict(recipe), tuple(forces)) for _, recipe, forces in player_specs]
        self._configure_mode_controls()
        for player, recipe, force_ids in player_specs:
            validate_forces(force_ids)
            player.deck = build_deck(
                recipe,
                owner=player,
                iid_factory=self.engine.state.allocate_iid,
            )
            self.rng.shuffle(player.deck)
            self.engine.deal_opening_hand(player)
            self.engine.install_forces(player, [
                ForceInstance(force=ALL_FORCES[fid], owner=player,
                              life=ALL_FORCES[fid].initial_life)
                for fid in force_ids
            ])
        if dice_event is not None:
            self._queue_animation_event(dice_event)
        if self.mode == "human-vs-ai":
            ai = p1 if self.human_side == "P2" else p2
            self.engine.mulligan(ai, self.engine.policy_for(ai).choose_mulligan(self.engine, ai))
            self._prompt_mulligan(p2 if self.human_side == "P2" else p1)
        elif self.mode == "god":
            if self.simultaneous_opening_mulligan:
                self._queue_simultaneous_opening_mulligans()
            else:
                self._prompt_mulligan(p1)
        elif self.mode == "debug-card-lab":
            self.engine.mulligan(p2, [])
            self.prompt = None
            self._options = {}
        else:
            for player in (p1, p2):
                self.engine.mulligan(player, self.engine.policy_for(player).choose_mulligan(self.engine, player))
            self._safe_begin_turn()

    def _configure_mode_controls(self) -> None:
        self.engine.ignore_hand_cap = self.mode == "debug-card-lab"
        if self.debug_control_both:
            self.engine.set_policies(self.human_policy, self.human_policy)
        elif self.mode == "human-vs-ai":
            if self.human_side == "P2":
                self.engine.set_policies(self.ai_policies[1], self.human_policy)
            else:
                self.engine.set_policies(self.human_policy, self.ai_policies[1])
        elif self.mode == "god":
            self.engine.set_policies(self.human_policy, self.human_policy)
        elif self.mode == "debug-card-lab":
            self.engine.set_policies(self.human_policy, PassOnlyPolicy())
        else:
            self.engine.set_policies(self.ai_policies[0], self.ai_policies[1])
        for seat, player in enumerate(self.engine.state.players):
            bind = getattr(self.engine.policy_for(player), "bind_deck", None)
            if bind is not None:
                bind(seat, *self._starting_decks[seat])

    def _rename_players_for_mode(self) -> None:
        p1, p2 = self.engine.state.players
        if self.mode == "human-vs-ai":
            p1.name, p2.name = ("AI", "You") if self.human_side == "P2" else ("You", "AI")
        elif self.mode == "god":
            p1.name, p2.name = "Player 1", "Player 2"
        elif self.mode == "debug-card-lab":
            p1.name, p2.name = "Debug", "Pass Bot"
        else:
            p1.name, p2.name = "AI 1", "AI 2"

    def set_mode(self, mode: str) -> None:
        if mode not in {"human-vs-ai", "ai-vs-ai", "god", "debug-card-lab"}:
            raise ValueError(f"unsupported mode {mode!r}")
        self.mode = mode
        if mode != "debug-card-lab":
            self.debug_control_both = False
        self._rename_players_for_mode()
        self._configure_mode_controls()
        if self._game_over is not None:
            return
        self._settle_uncontrolled_mulligans()
        if self.prompt is not None and not self._prompt_is_user_controlled():
            self._clear_prompt()
        if self.prompt is None and self.mode in USER_CONTROLLED_MODES:
            self._advance_after_user_choice(limit=200)

    def _settle_uncontrolled_mulligans(self) -> None:
        for player in self.engine.state.players:
            if player.mulligan_done or self._is_user_controlled(player):
                continue
            self.engine.mulligan(player, self.engine.policy_for(player).choose_mulligan(self.engine, player))
        if all(player.mulligan_done for player in self.engine.state.players) and self.engine.state.step is Step.START:
            self._clear_prompt()
            self._safe_begin_turn()

    def _prompt_controller(self) -> Player | None:
        if self.prompt is None:
            return None
        side_name = self.prompt.get("playerSide")
        if side_name:
            return next((player for player in self.engine.state.players if player.side.name == side_name), None)
        kind = self.prompt.get("kind")
        if kind == "main_action":
            return self.engine.state.active
        if kind == "attack_target" and self._attack is not None:
            return self._attack.attacker.owner
        if kind == "flash_action" and self._attack is not None:
            return self._attack.priority
        if kind == "blocker":
            return self.engine.state.opponent
        return None

    def _prompt_is_user_controlled(self) -> bool:
        if self.prompt is None:
            return False
        if self.prompt.get("kind") == "game_over":
            return True
        player = self._prompt_controller()
        return player is None or self._is_user_controlled(player)

    def _resolve_first_player(self, first_player: str) -> tuple[bool, dict[str, Any] | None]:
        if first_player == "roll":
            value = self.rng.randint(1, 6)
            first_seat = "left" if value % 2 == 1 else "right"
            return first_seat == "left", {
                "type": "dice_roll",
                "value": value,
                "firstSeat": first_seat,
            }
        return first_player != "ai", None

    def _safe_begin_turn(self) -> None:
        before = self._visual_state_snapshot()
        try:
            self.engine.begin_turn()
            self._record_visual_changes(before)
        except GameOver as exc:
            self._record_visual_changes(before)
            self._set_game_over(exc)

    def _set_game_over(self, exc: GameOver) -> None:
        self.engine.finish_magic_casts_on_game_over()
        self._record_visual_changes()
        self._queue_animation_event({
            "type": "game_result",
            "winnerSide": None if exc.winner is None else exc.winner.side.name,
        })
        self._game_over = {
            "winner": None if exc.winner is None else exc.winner.name,
            "reason": exc.reason,
        }
        self.prompt = {
            "id": self._next_prompt_id(),
            "kind": "game_over",
            "message": exc.reason,
            "options": [],
        }
        self._options = {}
        self._log_event(f"Game over: {exc.reason}", {
            "type": "game_over",
            "winnerName": None if exc.winner is None else exc.winner.name,
            "winnerSide": None if exc.winner is None else exc.winner.side.name,
            "reason": exc.reason,
        })
        self._record_ai_challenge_memory(exc)
        self._record_codeman_memory(exc)

    def _record_ai_challenge_memory(self, exc: GameOver) -> None:
        if self._ai_challenge_recorded or not self.challenge_metadata:
            return
        self._ai_challenge_recorded = True
        winner_side = None if exc.winner is None else exc.winner.side.name
        players = list(getattr(self.engine.state, "players", []))
        if not players:
            return
        player = self.human or players[0]
        opponent = players[1 - players.index(player)] if len(players) == 2 else None
        challenge_id = str(self.challenge_metadata.get("challengeId") or "ai_challenge")
        opponent_deck_id = str(self.challenge_metadata.get("opponentDeckId") or "opponent")
        match_id = (
            f"challenge-{self._safe_trace_component(challenge_id)}-"
            f"{self._safe_trace_component(opponent_deck_id)}-{self.seed}-{self.engine.state.turn}"
        )
        row = {
            "schema": 1,
            "kind": "ai_challenge_game",
            "challenge_id": challenge_id,
            "match_id": match_id,
            "mode": self.mode,
            "seed": self.seed,
            "player_side": player.side.name,
            "winner_side": winner_side,
            "turns": self.engine.state.turn,
            "reason": exc.reason,
            "opponent_ai_difficulty": self.opponent_ai_difficulty,
            "player_deck_id": self.challenge_metadata.get("playerDeckId"),
            "player_deck_name": self.challenge_metadata.get("playerDeckName"),
            "opponent_deck_id": self.challenge_metadata.get("opponentDeckId"),
            "opponent_deck_name": self.challenge_metadata.get("opponentDeckName"),
            "opponent_index": self.challenge_metadata.get("opponentIndex"),
            "collection_plan_matched": self.challenge_metadata.get("collectionPlanMatched"),
            "collection_plan_reason": self.challenge_metadata.get("collectionPlanReason"),
            "collection_plan_item": self.challenge_metadata.get("collectionPlanItem"),
            "recommended_next_at_start": self.challenge_metadata.get("recommendedNextAtStart"),
            "player_forces": self._force_ids(player),
            "opponent_forces": self._force_ids(opponent),
            "player_deck_recipe": self._deck_recipe_for_player(player),
            "opponent_deck_recipe": self._deck_recipe_for_player(opponent),
            "trace_path": None,
        }
        row["trace_path"] = self._write_ai_challenge_trace(row)
        try:
            path = self.codeman_memory_store.root / "ai_challenges" / "memory.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=True, sort_keys=True))
                handle.write("\n")
            self._prune_ai_challenge_memory(path, keep=20)
        except OSError:
            return

    def _prune_ai_challenge_memory(self, path: Path, *, keep: int) -> None:
        rows = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
        keep_count = max(0, int(keep))
        retained = rows[-keep_count:] if keep_count else []
        for row in rows[: len(rows) - len(retained)]:
            raw = row.get("trace_path") if isinstance(row, dict) else None
            if not isinstance(raw, str) or not raw:
                continue
            trace_path = self.codeman_memory_store.root / raw
            try:
                if trace_path.resolve().is_relative_to(self.codeman_memory_store.root.resolve()):
                    trace_path.unlink(missing_ok=True)
            except OSError:
                continue
        with path.open("w", encoding="utf-8") as handle:
            for row in retained:
                handle.write(json.dumps(row, ensure_ascii=True, sort_keys=True))
                handle.write("\n")

    def _write_ai_challenge_trace(self, row: dict[str, Any]) -> str | None:
        match_id = str(row.get("match_id") or "challenge-match")
        safe_match_id = self._safe_trace_component(match_id)
        if not safe_match_id:
            return None
        trace_rel = Path("ai_challenges") / "traces" / f"{safe_match_id}.json"
        trace_path = self.codeman_memory_store.root / trace_rel
        payload = {
            "schema": 1,
            "kind": "ai_challenge_trace",
            "matchId": match_id,
            "challenge": dict(self.challenge_metadata),
            "mode": row.get("mode"),
            "seed": row.get("seed"),
            "playerSide": row.get("player_side"),
            "winnerSide": row.get("winner_side"),
            "turns": row.get("turns"),
            "reason": row.get("reason"),
            "opponentAiDifficulty": row.get("opponent_ai_difficulty"),
            "collectionPlanMatched": row.get("collection_plan_matched"),
            "collectionPlanReason": row.get("collection_plan_reason"),
            "collectionPlanItem": row.get("collection_plan_item"),
            "recommendedNextAtStart": row.get("recommended_next_at_start"),
            "playerForces": list(row.get("player_forces") or []),
            "opponentForces": list(row.get("opponent_forces") or []),
            "playerDeckRecipe": dict(row.get("player_deck_recipe") or {}),
            "opponentDeckRecipe": dict(row.get("opponent_deck_recipe") or {}),
            "logText": list(self._log),
            "logEvents": list(self._codeman_trace_events),
            "stateSnapshots": list(self._codeman_trace_snapshots),
        }
        try:
            trace_path.parent.mkdir(parents=True, exist_ok=True)
            trace_path.write_text(
                json.dumps(payload, ensure_ascii=True, separators=(",", ":"), default=str),
                encoding="utf-8",
            )
        except OSError:
            return None
        return trace_rel.as_posix()

    def _record_codeman_memory(self, exc: GameOver) -> None:
        if self._codeman_memory_recorded:
            return
        self._codeman_memory_recorded = True
        winner_side = None if exc.winner is None else exc.winner.side.name
        players = list(getattr(self.engine.state, "players", []))
        if not players:
            return
        if self.mode == "human-vs-ai" and self.human in players:
            index = players.index(self.human)
        else:
            index = 0
        player = players[index]
        codeman_id = self._player_codeman_id(player)
        if not codeman_id:
            return
        opponent = players[1 - index] if len(players) == 2 else None
        row = {
            "match_id": f"web-{self.seed}-{self.engine.state.turn}-{index}",
            "mode": self.mode,
            "seed": self.seed,
            "player_seat": index,
            "player_side": player.side.name,
            "winner_side": winner_side,
            "turns": self.engine.state.turn,
            "reason": exc.reason,
            "opponent_ai_difficulty": self.opponent_ai_difficulty,
            "player_forces": self._force_ids(player),
            "opponent_forces": self._force_ids(opponent) if opponent is not None else [],
            "player_deck_recipe": self._deck_recipe_for_player(player),
            "opponent_deck_recipe": self._deck_recipe_for_player(opponent) if opponent is not None else {},
            "trace_path": None,
        }
        row["trace_path"] = self._write_codeman_trace(codeman_id, row)
        try:
            self.codeman_memory_store.append_game(codeman_id, row)
        except Exception:
            return

    def _write_codeman_trace(self, codeman_id: str, row: dict[str, Any]) -> str | None:
        safe_id = self._safe_trace_component(codeman_id)
        match_id = str(row.get("match_id") or "match")
        safe_match_id = self._safe_trace_component(match_id)
        if not safe_id or not safe_match_id:
            return None
        trace_rel = Path("codeman_ai") / safe_id / "traces" / f"{safe_match_id}.json"
        trace_path = self.codeman_memory_store.root / trace_rel
        payload = {
            "schema": 2,
            "kind": "codeman_game_trace",
            "matchId": match_id,
            "codemanId": safe_id,
            "mode": row.get("mode"),
            "seed": row.get("seed"),
            "playerSeat": row.get("player_seat"),
            "playerSide": row.get("player_side"),
            "winnerSide": row.get("winner_side"),
            "turns": row.get("turns"),
            "reason": row.get("reason"),
            "opponentAiDifficulty": row.get("opponent_ai_difficulty"),
            "playerForces": list(row.get("player_forces") or []),
            "opponentForces": list(row.get("opponent_forces") or []),
            "playerDeckRecipe": dict(row.get("player_deck_recipe") or {}),
            "opponentDeckRecipe": dict(row.get("opponent_deck_recipe") or {}),
            "logText": list(self._log),
            "logEvents": list(self._codeman_trace_events),
            "stateSnapshots": list(self._codeman_trace_snapshots),
        }
        try:
            trace_path.parent.mkdir(parents=True, exist_ok=True)
            trace_path.write_text(
                json.dumps(payload, ensure_ascii=True, separators=(",", ":"), default=str),
                encoding="utf-8",
            )
        except OSError:
            return None
        return trace_rel.as_posix()

    def _safe_trace_component(self, value: str) -> str:
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value or "").strip())
        return safe.strip("._")

    def _player_codeman_id(self, player: Player) -> str | None:
        profile = getattr(player, "profile", None)
        if isinstance(profile, dict):
            codeman_id = profile.get("codemanId")
            if codeman_id:
                return str(codeman_id)
        return None

    def _force_ids(self, player: Player | None) -> list[str]:
        if player is None:
            return []
        return [
            str(force.force.id)
            for force in getattr(player, "forces", [])
            if getattr(getattr(force, "force", None), "id", None)
        ]

    def _deck_recipe_for_player(self, player: Player | None) -> dict[str, int]:
        if player is None:
            return {}
        if player is self.engine.state.players[0]:
            return dict(self._player_recipe or KANATANA_YELLOW_RECIPE)
        if player is self.engine.state.players[1]:
            return dict(self._opponent_recipe or DEMETE_GREEN_RECIPE)
        return {}

    def _next_prompt_id(self) -> str:
        self._prompt_counter += 1
        return f"p{self._prompt_counter}"

    def _set_prompt(self, kind: str, message: str, options: list[tuple[str, str, Any, dict | None]] | list[tuple[str, str, Any]]) -> None:
        prompt_id = self._next_prompt_id()
        public_options = []
        self._options = {}
        for raw in options:
            if len(raw) == 3:
                option_id, label, value = raw
                meta = {}
            else:
                option_id, label, value, meta = raw
            self._options[option_id] = value
            public = {"id": option_id, "label": label}
            public.update(meta or {})
            public["id"] = option_id
            public_options.append(public)
        self.prompt = {
            "id": prompt_id,
            "kind": kind,
            "message": message,
            "options": public_options,
        }

    def _clear_prompt(self) -> None:
        self.prompt = None
        self._options = {}

    def _log_event(self, text: str, event: dict[str, Any] | None = None) -> None:
        self._log.append(text)
        payload = dict(event or {"type": "raw"})
        event_index = len(self._codeman_trace_events)
        snapshot_index = len(self._codeman_trace_snapshots)
        payload.setdefault("rawText", text)
        payload.setdefault("turn", self.engine.state.turn)
        payload.setdefault("phase", self.engine.state.phase.value)
        payload.setdefault("step", self.engine.state.step.value)
        payload.setdefault("activeSide", self.engine.state.active.side.name)
        payload["eventIndex"] = event_index
        payload["snapshotIndex"] = snapshot_index
        self._log_events.append(payload)
        self._codeman_trace_events.append(dict(payload))
        self._codeman_trace_snapshots.append(
            self._codeman_trace_snapshot(
                label=text,
                event_index=event_index,
            )
        )
        if len(self._log) > 80:
            del self._log[:-80]
        if len(self._log_events) > 80:
            del self._log_events[:-80]

    def _codeman_trace_snapshot(self, *, label: str, event_index: int | None = None) -> dict[str, Any]:
        state = serialize_state(
            self.engine,
            human=None,
            asset_index=self.asset_index,
            prompt=None,
            log=list(self._log),
            log_events=list(self._log_events),
            mode=self.mode,
            game_over=self._game_over,
            reveal_all_hands=True,
            animation_events=[],
        )
        state["seed"] = self.seed
        state["opponentAiDifficulty"] = self.opponent_ai_difficulty
        if self.challenge_metadata:
            state["aiChallenge"] = dict(self.challenge_metadata)
        state["debugControlBoth"] = self.debug_control_both
        state = self._compact_codeman_trace_state(state)
        return {
            "schema": 2,
            "index": len(self._codeman_trace_snapshots),
            "eventIndex": event_index,
            "label": str(label),
            "turn": self.engine.state.turn,
            "phase": self.engine.state.phase.value,
            "step": self.engine.state.step.value,
            "activeSide": self.engine.state.active.side.name,
            "animationEvents": list(self._animation_events),
            "state": state,
        }

    def _compact_codeman_trace_state(self, state: dict[str, Any]) -> dict[str, Any]:
        allowed_state_keys = {
            "mode",
            "turn",
            "phase",
            "step",
            "activeSide",
            "humanSide",
            "gameOver",
            "players",
            "seed",
            "opponentAiDifficulty",
            "debugControlBoth",
        }
        compact = {key: state[key] for key in allowed_state_keys if key in state}
        players = state.get("players")
        if isinstance(players, dict):
            compact["players"] = {
                key: self._compact_codeman_trace_player(value)
                for key, value in players.items()
                if isinstance(value, dict)
            }
        return compact

    def _compact_codeman_trace_player(self, player: dict[str, Any]) -> dict[str, Any]:
        allowed_player_keys = {
            "name",
            "side",
            "isFirstPlayer",
            "profile",
            "life",
            "maxLife",
            "deckCount",
            "deckVisualTier",
            "handCount",
            "trashCount",
            "movementRightCount",
            "movementRightTotal",
            "baseSummary",
        }
        compact = {key: player[key] for key in allowed_player_keys if key in player}
        for key in ("hand", "field", "base", "resolving", "trash"):
            compact[key] = [
                self._compact_codeman_trace_card(card)
                for card in player.get(key, [])
                if isinstance(card, dict)
            ]
        compact["forces"] = [
            self._compact_codeman_trace_force(force)
            for force in player.get("forces", [])
            if isinstance(force, dict)
        ]
        return compact

    def _compact_codeman_trace_card(self, card: dict[str, Any]) -> dict[str, Any]:
        allowed_card_keys = {
            "iid",
            "cardId",
            "ownerSide",
            "nameJp",
            "nameEn",
            "nameZh",
            "type",
            "cost",
            "manaColor",
            "bp",
            "dp",
            "effectiveBp",
            "effectiveDp",
            "rested",
            "area",
            "keywords",
            "faceDown",
            "assetId",
            "assetUrl",
            "assetUrlEn",
        }
        return {key: card[key] for key in allowed_card_keys if key in card}

    def _compact_codeman_trace_force(self, force: dict[str, Any]) -> dict[str, Any]:
        allowed_force_keys = {
            "id",
            "ownerSide",
            "nameJp",
            "nameZh",
            "life",
            "initialLife",
            "maxLife",
            "destroyed",
            "rested",
            "assetId",
            "assetUrl",
        }
        return {key: force[key] for key in allowed_force_keys if key in force}

    def _card_log_payload(self, ci: CardInstance | None) -> dict[str, Any] | None:
        if ci is None:
            return None
        return serialize_card(self.engine, ci, self.asset_index)

    def _force_log_payload(self, fi: ForceInstance | None) -> dict[str, Any] | None:
        if fi is None:
            return None
        return serialize_force(self.engine, fi, self.asset_index)

    def _player_log_payload(self, player: Player) -> dict[str, str]:
        return {"playerName": player.name, "playerSide": player.side.name}

    def _find_card_for_action(self, actor: Player, action: Action) -> CardInstance | None:
        iid = action.payload.get("iid") or action.payload.get("attacker_iid")
        if iid is None:
            return None
        zones = actor.hand + actor.base + actor.field
        if action.kind == "activate_flash_ability":
            zones = self.engine.state.active.field + self.engine.state.opponent.field
        try:
            return self.engine._find(zones, iid)
        except IllegalActionError:
            return None

    def _replacement_card_for_action(self, actor: Player, action: Action) -> CardInstance | None:
        if "replace_base_iid" in action.payload:
            try:
                return self.engine._find(actor.base, action.payload["replace_base_iid"])
            except IllegalActionError:
                return None
        if "replace_field_iid" in action.payload:
            try:
                return self.engine._find(actor.field, action.payload["replace_field_iid"])
            except IllegalActionError:
                return None
        return None

    def _action_log_event(self, actor: Player, action: Action, label: str) -> dict[str, Any]:
        event: dict[str, Any] = {
            "type": "action",
            "actorName": actor.name,
            "actorSide": actor.side.name,
            "actionKind": action.kind,
            "label": label,
        }
        try:
            from zz.rl_training import _action_to_dict

            event["action"] = _action_to_dict(action, engine=self.engine, player=actor)
        except Exception:
            event["action"] = {"kind": action.kind, "payload": dict(action.payload)}
        card = self._find_card_for_action(actor, action)
        if card is not None:
            event["card"] = self._card_log_payload(card)
        replacement = self._replacement_card_for_action(actor, action)
        if replacement is not None:
            event["replacementCard"] = self._card_log_payload(replacement)
        if action.kind == "swap_mana_color":
            event["newColor"] = Color(action.payload["new_color"]).name
        if action.kind == "move_card":
            event["direction"] = action.payload.get("direction")
        return event

    def _target_log_payload(self, target: AttackTarget) -> dict[str, Any]:
        if target.kind is AttackTargetKind.PLAYER:
            return {
                "type": "player",
                "playerName": target.ref.name,
                "playerSide": target.ref.side.name,
            }
        if target.kind is AttackTargetKind.FORCE:
            return {
                "type": "force",
                "force": self._force_log_payload(target.ref),
            }
        return {
            "type": "minion",
            "card": self._card_log_payload(target.ref),
        }

    def _target_animation_payload(self, target: AttackTarget) -> dict[str, Any]:
        if target.kind is AttackTargetKind.PLAYER:
            return {
                "targetKind": "player",
                "targetSide": target.ref.side.name,
                "targetForceId": None,
                "targetCardIid": None,
            }
        if target.kind is AttackTargetKind.FORCE:
            return {
                "targetKind": "force",
                "targetSide": target.ref.owner.side.name,
                "targetForceId": target.ref.force.id,
                "targetCardIid": None,
            }
        return {
            "targetKind": "card",
            "targetSide": target.ref.owner.side.name,
            "targetForceId": None,
            "targetCardIid": target.ref.iid,
        }

    def _queue_attack_animation_event(self, attacker: CardInstance, target: AttackTarget) -> None:
        event = {
            "type": "attack",
            "side": attacker.owner.side.name,
            "attacker": self._card_log_payload(attacker),
            "attackerIid": attacker.iid,
        }
        event.update(self._target_animation_payload(target))
        self._queue_animation_event(event)

    def _pending_attack_payload(self) -> dict[str, Any] | None:
        if self._attack is None or self._attack.target is None:
            return None
        event = {
            "type": "attack",
            "side": self._attack.attacker.owner.side.name,
            "attacker": self._card_log_payload(self._attack.attacker),
            "attackerIid": self._attack.attacker.iid,
        }
        event.update(self._target_animation_payload(self._attack.target))
        return event

    def _queue_block_animation_event(self, attacker: CardInstance, blocker: CardInstance) -> None:
        self._queue_animation_event({
            "type": "block",
            "side": attacker.owner.side.name,
            "targetSide": blocker.owner.side.name,
            "attacker": self._card_log_payload(attacker),
            "attackerIid": attacker.iid,
            "blocker": self._card_log_payload(blocker),
            "blockerIid": blocker.iid,
        })

    def _visual_state_snapshot(self) -> dict[str, Any]:
        players = {}
        forces = {}
        for player in self.engine.state.players:
            side = player.side.name
            players[side] = player.life
            for index, force in enumerate(player.forces):
                key = f"{side}:{index}:{force.force.id}"
                forces[key] = {
                    "side": side,
                    "forceId": force.force.id,
                    "life": force.life,
                    "destroyed": force.destroyed,
                }
        return {
            "turn": self.engine.state.turn,
            "activeSide": self.engine.state.active.side.name,
            "phase": self.engine.state.phase.value,
            "step": self.engine.state.step.value,
            "players": players,
            "forces": forces,
        }

    def _refresh_visual_snapshot(self) -> None:
        self._visual_snapshot = self._visual_state_snapshot()

    def _queue_animation_event(self, event: dict[str, Any]) -> None:
        if event.get("type") == "status_applied":
            if self._animation_events and self._animation_events[-1].get("type") == "status_applied":
                last = self._animation_events[-1]
                targets = last["targets"]
                additions = [target for target in event["targets"] if target not in targets]
                if additions:
                    self._animation_events[-1] = {**last, "targets": targets + additions}
                return
            self._status_animation_id += 1
            event = {**event, "statusId": self._status_animation_id, "targets": list(event["targets"])}
        if event.get("type") == "refresh" and self._animation_events:
            last = self._animation_events[-1]
            if last.get("type") == "refresh" or (
                last.get("type") == "phase" and last.get("phase") == "refresh"
            ):
                last.setdefault("cards", []).extend(event.get("cards") or [])
                last.setdefault("forces", []).extend(event.get("forces") or [])
                return
        self._animation_events.append(event)

    def _zone_move_summon_fx(self, from_area: AreaType, to_area: AreaType) -> str | None:
        if to_area is not AreaType.FIELD:
            return None
        if from_area is AreaType.TRASH:
            return "graveyard"
        if from_area is AreaType.HAND:
            return "hand"
        if from_area is AreaType.DECK:
            return "deck"
        return None

    def _queue_zone_move_animation_event(
            self,
            ci: CardInstance,
            from_area: AreaType,
            to_area: AreaType,
            *,
            cause: str | None = None,
            revealed: bool = False,
            reveal_reason: str | None = None,
    ) -> None:
        if from_area is to_area:
            return
        event = {
            "type": "zone_move",
            "side": ci.owner.side.name,
            "fromArea": from_area.value,
            "toArea": to_area.value,
            "card": serialize_card(self.engine, ci, self.asset_index),
        }
        if cause is not None:
            event["cause"] = cause
        if revealed:
            event["revealed"] = True
            if reveal_reason:
                event["revealReason"] = reveal_reason
        summon_fx = self._zone_move_summon_fx(from_area, to_area)
        if summon_fx is not None:
            event["summonFx"] = summon_fx
        self._queue_animation_event(event)

    def _effect_text_segments(self, text: str) -> list[tuple[tuple[str, ...], str]]:
        # Some translated headings wrap mid-word or contain literal line breaks.
        text = (text or "").replace("\\n", "\n")
        text = re.sub(r"(?<=\.)[ \t]+(?=\[(?:Main|Passive|When Blessed)\])", "\n", text)
        text = text.replace("。«ベース»", "。\n《ベース》\n")
        if text.startswith("“") and "”" not in text:
            text = text[1:]
        # Keep wrapped markers intact in the displayed source text. Only
        # normalize their whitespace for comparison with timing names.
        lines = re.split(r"\r?\n(?![^\n【】\[\]]*[\]】])", text)
        segments: list[tuple[tuple[str, ...], list[str]]] = []
        current_markers: tuple[str, ...] = ()
        current_lines: list[str] = []
        marker_pattern = re.compile(r"【([^】]+)】|［([^］]+)］|\[([^\]]+)\]")
        timing_markers = {
            "常時", "常时", "Passive", "自分のターン", "相手のターン",
            "Evolve",
            "自己回合", "对手回合", "On Your Turn", "On Opponent's Turn", "On Your Opponent's Turn",
        }
        for timing, label in TIMING_LABELS.items():
            timing_markers.update(self._effect_marker_candidates(timing, label))
        timing_markers = {marker.casefold() for marker in timing_markers}
        quote_closers: list[str] = []
        grant_body = False
        quote_pairs = {"「": "」", "『": "』", "“": "”"}
        # A mistranscribed list of quoted names can otherwise swallow the next heading.
        if text.count('"') % 2 == 0:
            quote_pairs['"'] = '"'
        zone_only = re.compile(r"^(?:《[^》]+》|<[^>]+>)$")
        pending_zone_lines: list[str] = []
        for line in lines:
            stripped = line.strip()
            # A standalone zone tag belongs to the following clause, not the
            # clause that happened to precede it.
            if not quote_closers and not grant_body and zone_only.fullmatch(stripped):
                pending_zone_lines.append(stripped)
                continue
            # Only a top-level heading opens a clause. Bracketed keywords in
            # its body and quoted timings in granted abilities stay with it.
            heading = re.sub(r"^(?:《[^》]+》|[/«<]*<[^>]+>|:)\s*", "", stripped)
            if re.match(r"^(?:進化|进化|Evolve|Evoive)[:：]", heading):
                heading = "[Evolve] " + heading
            raw_markers: list[str] = []
            if not quote_closers and not grant_body:
                position = 0
                while match := marker_pattern.match(heading, position):
                    marker = next(part for part in match.groups() if part)
                    raw_markers.append(marker.replace("\n", " " if match.group(3) else ""))
                    position = match.end()
                    separator = re.match(r"\s*(?:[&＆/／]\s*)?", heading[position:])
                    position += separator.end()
            marker_parts: list[str] = []
            for marker in raw_markers:
                marker_parts.append(marker)
                marker_parts.extend(part for part in re.split(r"[／/・：:]", marker) if part)
            markers = tuple(dict.fromkeys(marker_parts))
            if any(marker.casefold() in timing_markers for marker in markers):
                if current_markers or current_lines:
                    segments.append((current_markers, current_lines))
                current_markers = markers
                current_lines = [*pending_zone_lines, stripped]
                pending_zone_lines = []
            elif pending_zone_lines:
                if current_markers or current_lines:
                    segments.append((current_markers, current_lines))
                current_markers = ()
                current_lines = [*pending_zone_lines, stripped]
                pending_zone_lines = []
            else:
                current_lines.append(stripped)
            for char in stripped:
                if quote_closers and char == quote_closers[-1]:
                    quote_closers.pop()
                elif char in quote_pairs:
                    quote_closers.append(quote_pairs[char])
            if re.search(r"(?:receives?|gains?|give|grant).*(?:following abilities|following ability)", stripped, re.I):
                grant_body = True
        if pending_zone_lines:
            if current_markers or current_lines:
                segments.append((current_markers, current_lines))
                current_markers = ()
                current_lines = list(pending_zone_lines)
            else:
                current_lines.extend(pending_zone_lines)
        if current_markers or current_lines:
            segments.append((current_markers, current_lines))
        return [
            (markers, "\n".join(part for part in segment_lines if part).strip())
            for markers, segment_lines in segments
            if any(part.strip() for part in segment_lines)
        ]

    def _effect_marker_candidates(self, timing: EffectTiming | None, timing_label: str | None) -> set[str]:
        candidates = {timing_label} if timing_label else set()
        if timing in TIMING_LABELS:
            candidates.add(TIMING_LABELS[timing])
        if timing is EffectTiming.ON_CAST_MAGIC:
            candidates.update({"メイン", "フラッシュ"})
        for label in list(candidates):
            candidates.update(part for part in re.split(r"[／/・：:]", label or "") if part)
        # Match semantic timing in each language. Keyword/Boost prefaces can
        # shift paragraph indexes, so indexes are not translation identities.
        aliases = {
            "常時": ("常时", "Passive", "Constant"),
            "召喚時": ("召唤时", "When Summoned"),
            "配置時": ("配置时", "When Placed"),
            "メイン": ("主要", "主阶段", "Main"),
            "フラッシュ": ("闪现", "Flash"),
            "アタック時": ("攻击时", "When Attacking"),
            "ブロック時": ("阻挡时", "When Blocking"),
            "破壊時": ("破坏时", "When Destroyed"),
            "ダメージ時": ("伤害时", "When Dealing Damage"),
            "フォースダメージ時": ("Force伤害时", "When Dealing Force Damage"),
            "カード使用時": ("卡牌使用时", "When a Card Is Used"),
            "フォース破壊時": ("Force破坏时", "When a Force Is Destroyed"),
            "バトル勝利時": ("战斗胜利时", "When Winning a Battle"),
            "フィールドに出る": ("进入场地时", "When Entering the Field"),
            "加護時": ("加护时", "When Boosted", "When Blessed"),
            "変形時": ("变形时", "When Transformed"),
            "変身時": ("变身时", "When Morphed"),
            "フォースレスト時": ("Force横置时", "When Force Rested"),
            "デッキから破棄された時": ("从卡组废弃时", "When Discarded from Deck"),
            "移動時": ("移动时", "When Moving"),
            "後退時": ("后退时", "When Retreating"),
            "自分のターン": ("自己回合", "On Your Turn"),
            "相手のターン": ("对手回合", "On Opponent's Turn", "On Your Opponent's Turn"),
            "自分のターン開始時": ("自己回合开始时", "自己的回合开始时", "At the Start of Your Turn"),
            "自分のターン終了時": ("自己回合结束时", "自己的回合结束时", "At the End of Your Turn"),
        }
        for label in list(candidates):
            candidates.update(aliases.get(label, ()))
        return {candidate for candidate in candidates if candidate}

    def _card_ability_by_language(self, ci: CardInstance) -> dict[str, str]:
        translation = card_translation(ci.card.id)
        return {
            "jp": card_japanese_ability(ci.card),
            "zh": _first(translation.get("ability_zh")),
            "en": _first(translation.get("ability_en"), getattr(ci.card, "ability_en", "")),
        }

    def _matched_effect_segment(
            self,
            ci: CardInstance,
            effect: Any,
            ability: str,
    ) -> tuple[str | None, int | None]:
        timing = getattr(effect, "timing", getattr(effect, "when", None))
        continuous_markers = {"常時", "自分のターン", "相手のターン"}
        timing_label = getattr(effect, "official_timing", None) or TIMING_LABELS.get(timing)
        # Evolution already has its own animation. Its ON_SUMMON listener
        # must not announce the beast's unrelated summon ability again.
        if timing is EffectTiming.CONTINUOUS or timing_label == "進化":
            return None, None
        official_effect = getattr(effect, "official_effect", None)
        official_condition = getattr(effect, "official_condition", None)
        if not ability:
            prefix = "".join(f"【{part}】" for part in (timing_label, official_condition) if part)
            template_id = getattr(effect, "template_id", None)
            fallback = "\n".join(part for part in (prefix, official_effect) if part)
            fallback = fallback or str(template_id or timing_label or "Effect")
            return fallback, None
        wanted = self._effect_marker_candidates(timing, timing_label)
        wanted.update(self._effect_marker_candidates(None, official_condition))
        wanted_lower = {marker.casefold() for marker in wanted}
        printed = {m.casefold() for m in self._effect_marker_candidates(None, timing_label)}

        def _norm_clause_text(text: str | None) -> str:
            return re.sub(r"[\s。．、,.\u3000]+", "", text or "").casefold()

        def _matching_segments(text_block: str) -> list[tuple[int, tuple[str, ...], str]]:
            parsed = self._effect_text_segments(text_block)
            matches = [
                (index, markers, segment)
                for index, (markers, segment) in enumerate(parsed)
                if wanted_lower.intersection(marker.casefold() for marker in markers)
            ]
            # Prefer the printed heading over the generic engine event.
            return [row for row in matches if printed.intersection(m.casefold() for m in row[1])] or matches

        def _text_match_ordinal(candidates: list[tuple[int, tuple[str, ...], str]]) -> int | None:
            norm_effect = _norm_clause_text(official_effect)
            norm_cond = _norm_clause_text(official_condition)
            if not norm_effect and not norm_cond:
                return None
            scored: list[tuple[int, int]] = []
            for pos, (_idx, _markers, segment) in enumerate(candidates):
                norm_seg = _norm_clause_text(segment)
                score = 0
                if norm_effect and norm_effect in norm_seg:
                    score += 2
                if norm_cond and norm_cond in norm_seg:
                    score += 1
                if score > 0:
                    scored.append((score, pos))
            if not scored:
                # A callback can describe only part of a printed paragraph.
                # Use an exact condition or action only if it identifies one
                # paragraph unambiguously (two callbacks can share it).
                parts = {_norm_clause_text(p) for p in re.split(r"[、。]", official_effect or "") if p.strip()}
                positions = {
                    pos for pos, (_, _, segment) in enumerate(candidates)
                    if any(part and part in _norm_clause_text(segment) for part in parts)
                }
                return next(iter(positions)) if len(positions) == 1 else None
            max_score = max(score for score, _pos in scored)
            best = [pos for score, pos in scored if score == max_score]
            return best[0] if len(best) == 1 else None

        def _pick_candidate(candidates: list[tuple[int, tuple[str, ...], str]]) -> tuple[str | None, int | None]:
            if not candidates:
                return None, None
            if len(candidates) == 1:
                idx, markers, segment = candidates[0]
                if timing is EffectTiming.CONTINUOUS and continuous_markers.intersection(markers):
                    return None, None
                return segment, idx
            chosen_pos = _text_match_ordinal(candidates)
            if chosen_pos is None:
                jp_ability = card_japanese_ability(ci.card)
                if jp_ability and jp_ability != ability:
                    jp_candidates = _matching_segments(jp_ability)
                    if jp_candidates:
                        chosen_pos = _text_match_ordinal(jp_candidates)
            if chosen_pos is None:
                card_effects = getattr(ci.card, "effects", ()) or ()
                matching_effects = [
                    eff for eff in card_effects
                    if getattr(eff, "timing", getattr(eff, "when", None)) is not EffectTiming.CONTINUOUS
                    and {
                        marker.casefold()
                        for marker in self._effect_marker_candidates(
                            getattr(eff, "timing", getattr(eff, "when", None)),
                            getattr(eff, "official_timing", None),
                        )
                    }.intersection(wanted_lower)
                ]
                for ord_idx, eff in enumerate(matching_effects):
                    if eff is effect:
                        chosen_pos = ord_idx
                        break
            if chosen_pos is None or chosen_pos >= len(candidates):
                chosen_pos = 0
            idx, markers, segment = candidates[chosen_pos]
            if timing is EffectTiming.CONTINUOUS and continuous_markers.intersection(markers):
                return None, None
            return segment, idx

        top_candidates = _matching_segments(ability)
        if top_candidates:
            return _pick_candidate(top_candidates)
        # A granted callback later resolves under the timing inside its quoted
        # rule, while the granting callback above keeps the complete parent.
        granted_texts = [
            next(part for part in match.groups() if part is not None)
            for match in re.finditer(r'「([^」]*)」|『([^』]*)』|“([^”]*)”|"([^"]*)"', ability, re.S)
        ]
        following = re.search(r"(?:following abilities|following ability)[^\n]*\n(.+)", ability, re.I | re.S)
        if following:
            granted_texts.append(following.group(1))
        for granted in granted_texts:
            granted_candidates = _matching_segments(granted)
            if granted_candidates:
                segment, _ = _pick_candidate(granted_candidates)
                if segment is not None:
                    return segment, None
        return None, None

    def _effect_event_texts(self, ci: CardInstance, effect: Any, ctx: Context | None = None) -> dict[str, str]:
        abilities = self._card_ability_by_language(ci)
        condition = getattr(effect, "official_condition", None)
        if getattr(effect, "template_id", None) == "draw_cards" and cooperation_requirement(condition or ""):
            zh_header = next((line for line in abilities["zh"].splitlines() if "连携" in line), "【连携】")
            en_header = next((line for line in abilities["en"].splitlines() if line.startswith("Chain:")), "[Chain]")
            return {
                "jp": f"{condition}\n{effect.official_effect}",
                "zh": f"{zh_header}\n抽一张牌。",
                "en": f"{en_header}\nDraw one card.",
            }
        jp_text, _ = self._matched_effect_segment(ci, effect, abilities["jp"] or abilities["en"])
        if not jp_text:
            return {}
        texts = {"jp": jp_text}
        for lang in ("zh", "en"):
            ability = abilities[lang]
            if not ability:
                continue
            text, _ = self._matched_effect_segment(ci, effect, ability)
            if text:
                texts[lang] = text
                continue
            translated = self._effect_text_segments(ability)
            if jp_text == abilities["jp"] and len(translated) == 1:
                texts[lang] = ability
            elif len(translated) == 2 and not translated[0][0] and "Evolve" in translated[1][0]:
                # Some beast translations omit the sole heading before Evolve.
                original = self._effect_text_segments(abilities["jp"])
                if len(original) == 2 and original[0][1] == jp_text and "Evolve" in original[1][0]:
                    texts[lang] = translated[0][1]
        return texts

    def _effect_text_fields(self, ci: CardInstance, effect: Any, ctx: Context | None = None) -> dict[str, str]:
        texts = self._effect_event_texts(ci, effect, ctx)
        if not texts:
            return {}
        fields = {
            "effectText": texts.get("jp") or texts.get("zh") or texts.get("en") or "",
        }
        if texts.get("jp"):
            fields["effectTextJp"] = texts["jp"]
        if texts.get("zh"):
            fields["effectTextZh"] = texts["zh"]
        if texts.get("en"):
            fields["effectTextEn"] = texts["en"]
        return fields

    def _effect_event_text(self, ci: CardInstance, effect: Any, ctx: Context | None = None) -> str | None:
        return self._effect_event_texts(ci, effect, ctx).get("jp")

    def _drain_effect_events(self) -> None:
        while self.engine.effect_events:
            ci, effect, ctx = self.engine.effect_events.pop(0)
            fields = self._effect_text_fields(ci, effect, ctx)
            if not fields:
                continue
            self._queue_animation_event({
                "type": "effect",
                "side": ci.owner.side.name,
                "card": serialize_card(self.engine, ci, self.asset_index),
                **fields,
            })

    def _drain_destroy_events(self) -> None:
        while self.engine.destroy_events:
            ci = self.engine.destroy_events.pop(0)
            self._queue_animation_event({
                "type": "destroy",
                "side": ci.owner.side.name,
                "card": serialize_card(self.engine, ci, self.asset_index),
            })

    def _animation_event_from_engine_visual_event(self, event: dict[str, Any]) -> dict[str, Any] | None:
        event_type = event.get("type")
        if event_type in ("evolution", "transform"):
            return {
                "type": event_type,
                "side": event["side"],
                "cards": [
                    {
                        "area": entry["area"],
                        "before": serialize_card(self.engine, entry["before"], self.asset_index),
                        "after": serialize_card(self.engine, entry["after"], self.asset_index),
                    }
                    for entry in event["cards"]
                ],
            }
        if event_type == "effect":
            ci = event["card"]
            fields = self._effect_text_fields(ci, event.get("effect"), event.get("ctx"))
            if not fields:
                return None
            return {
                "type": "effect",
                "side": ci.owner.side.name,
                "card": serialize_card(self.engine, ci, self.asset_index),
                **fields,
            }
        if event_type == "destroy":
            ci = event["card"]
            animation_event = {
                "type": "destroy",
                "side": ci.owner.side.name,
                "card": serialize_card(self.engine, ci, self.asset_index),
                "cause": event["cause"],
                "sourceCard": event["sourceCard"],
            }
            if event.get("fromArea"):
                animation_event["fromArea"] = event["fromArea"]
            return animation_event
        if event_type == "zone_move":
            ci = event["card"]
            from_area = event["from"]
            to_area = event["to"]
            if from_area is AreaType.DECK and to_area is AreaType.HAND and not event.get("revealed"):
                return {
                    "type": "draw",
                    "side": ci.owner.side.name,
                    "playerKey": self._player_key(ci.owner),
                    "count": 1,
                    "cards": [serialize_card(self.engine, ci, self.asset_index)],
                }
            animation_event = {
                "type": "zone_move",
                "side": ci.owner.side.name,
                "fromArea": from_area.value,
                "toArea": to_area.value,
                "card": serialize_card(self.engine, ci, self.asset_index),
            }
            if event.get("cause") is not None:
                animation_event["cause"] = event["cause"]
            if event.get("revealed"):
                animation_event["revealed"] = True
                if event.get("revealReason"):
                    animation_event["revealReason"] = event["revealReason"]
            summon_fx = self._zone_move_summon_fx(from_area, to_area)
            if summon_fx is not None:
                animation_event["summonFx"] = summon_fx
            return animation_event
        if event_type == "refresh":
            animation_event = {
                "type": "refresh",
                "side": event.get("side"),
                "cards": [],
                "forces": [],
            }
            if event.get("targetKind") == "force":
                animation_event["forces"].append({
                    "forceId": event.get("forceId"),
                    "side": event.get("side"),
                })
            else:
                ci = event["card"]
                animation_event["side"] = ci.owner.side.name
                animation_event["cards"].append(serialize_card(self.engine, ci, self.asset_index))
            return animation_event
        if event_type in {"turn_begin", "phase", "damage", "heal", "status_applied"}:
            return dict(event)
        return None

    def _life_event_key(self, event: dict[str, Any]) -> tuple[str, str, str | None] | None:
        if event.get("type") not in {"damage", "heal"}:
            return None
        return (
            str(event.get("targetKind") or ""),
            str(event.get("side") or ""),
            None if event.get("forceId") is None else str(event.get("forceId")),
        )

    def _insert_uncovered_life_events(self, events: list[dict[str, Any]]) -> None:
        if not events:
            return
        heals = [event for event in events if event.get("type") == "heal"]
        others = [event for event in events if event.get("type") != "heal"]
        turn_advance_at = next(
            (
                index
                for index, event in enumerate(self._animation_events)
                if event.get("type") in {"turn_begin", "draw"}
            ),
            None,
        )
        if heals and turn_advance_at is not None:
            self._animation_events[turn_advance_at:turn_advance_at] = heals
        else:
            self._animation_events.extend(heals)
        self._animation_events.extend(others)

    def _drain_ordered_engine_visual_events(self) -> set[tuple[str, str, str | None]] | None:
        if not getattr(self.engine, "visual_events", None):
            return None
        covered_life_events: set[tuple[str, str, str | None]] = set()
        while self.engine.visual_events:
            event = self.engine.visual_events.pop(0)
            animation_event = self._animation_event_from_engine_visual_event(event)
            if animation_event is None:
                continue
            life_key = self._life_event_key(animation_event)
            if life_key is not None:
                covered_life_events.add(life_key)
            self._queue_animation_event(animation_event)
        self.engine.zone_move_events.clear()
        self.engine.effect_events.clear()
        self.engine.destroy_events.clear()
        return covered_life_events

    def _drain_zone_move_events(self) -> None:
        while self.engine.zone_move_events:
            event = self.engine.zone_move_events.pop(0)
            ci = event["card"]
            from_area = event["from"]
            to_area = event["to"]
            self._queue_zone_move_animation_event(
                ci,
                from_area,
                to_area,
                cause=event.get("cause"),
                revealed=bool(event.get("revealed")),
                reveal_reason=event.get("revealReason"),
            )

    def _player_key(self, player: Player) -> str:
        return "human" if player is self.engine.state.players[0] else "opponent"

    def _queue_phase_event(self, snapshot: dict[str, Any]) -> None:
        phase_by_step = {
            "mana": "mana",
            "main": "main",
        }
        phase = phase_by_step.get(snapshot["step"])
        if phase is None:
            return
        self._queue_animation_event({
            "type": "phase",
            "phase": phase,
            "side": snapshot["activeSide"],
        })

    def _record_visual_changes(self, before: dict[str, Any] | None = None) -> None:
        if before is None:
            before = self._visual_snapshot
        current = self._visual_state_snapshot()
        covered_life_events = self._drain_ordered_engine_visual_events()
        if before is None:
            if covered_life_events is None:
                self._drain_zone_move_events()
                self._drain_effect_events()
                self._drain_destroy_events()
            self._visual_snapshot = current
            return

        if covered_life_events is None:
            covered_life_events = set()
            if (
                current["step"] == "mana"
                and (
                    before["turn"] != current["turn"]
                    or before["activeSide"] != current["activeSide"]
                    or before["step"] != current["step"]
                )
            ):
                self._queue_animation_event({
                    "type": "turn_begin",
                    "side": current["activeSide"],
                    "turn": current["turn"],
                })
                self._queue_phase_event(current)
            elif before["step"] != current["step"]:
                self._queue_phase_event(current)

            self._drain_zone_move_events()
            self._drain_effect_events()
            self._drain_destroy_events()

        snapshot_life_events: list[dict[str, Any]] = []
        for side, life in current["players"].items():
            old_life = before["players"].get(side)
            if old_life is None or old_life == life:
                continue
            if ("player", side, None) in covered_life_events:
                continue
            event_type = "damage" if life < old_life else "heal"
            snapshot_life_events.append({
                "type": event_type,
                "targetKind": "player",
                "side": side,
                "amount": abs(life - old_life),
            })

        for key, force in current["forces"].items():
            old_force = before["forces"].get(key)
            if old_force is None or old_force["life"] == force["life"]:
                continue
            if ("force", force["side"], force["forceId"]) in covered_life_events:
                continue
            event_type = "damage" if force["life"] < old_force["life"] else "heal"
            snapshot_life_events.append({
                "type": event_type,
                "targetKind": "force",
                "side": force["side"],
                "forceId": force["forceId"],
                "amount": abs(force["life"] - old_force["life"]),
            })

        self._insert_uncovered_life_events(snapshot_life_events)
        self._visual_snapshot = current

    def _make_mulligan_prompt_state(self, player: Player) -> dict[str, Any]:
        prompt_id = self._next_prompt_id()
        options = {
            "keep": {"choice": "keep", "player": player},
            "redraw_selected": {"choice": "selected", "player": player},
        }
        return {
            "prompt": {
                "id": prompt_id,
                "kind": "mulligan",
                "message": f"{player.name}: Opening hand",
                "options": [
                    {"id": "keep", "label": "Keep"},
                    {"id": "redraw_selected", "label": "Redraw Selected"},
                ],
                "playerSide": player.side.name,
            },
            "options": options,
        }

    def _queue_simultaneous_opening_mulligans(self) -> None:
        self.prompt = None
        self._options = {}
        self._pending_mulligans = {
            player.side.name: self._make_mulligan_prompt_state(player)
            for player in self.engine.state.players
        }

    def _prompt_record_for_id(self, prompt_id: str) -> tuple[dict | None, dict[str, Any] | None, str | None]:
        if self.prompt is not None and prompt_id == self.prompt["id"]:
            return self.prompt, self._options, None
        for side, record in self._pending_mulligans.items():
            if record["prompt"]["id"] == prompt_id:
                return record["prompt"], record["options"], side
        return None, None, None

    def prompt_for_side(self, side: str) -> dict | None:
        pending = self._pending_mulligans.get(side)
        if pending is not None:
            return pending["prompt"]
        if self.prompt is not None and self.prompt_controller_side() == side:
            return self.prompt
        return None

    def player_owns_prompt(self, side: str, prompt_id: str) -> bool:
        prompt, _options, pending_side = self._prompt_record_for_id(prompt_id)
        if prompt is None:
            return False
        if pending_side is not None:
            return pending_side == side
        return self.prompt_controller_side() == side

    def pending_mulligan_sides(self) -> tuple[str, ...]:
        return tuple(sorted(self._pending_mulligans))

    def _prompt_mulligan(self, player: Player) -> None:
        self._set_prompt("mulligan", f"{player.name}: Opening hand", [
            ("keep", "Keep", {"choice": "keep", "player": player}),
            ("redraw_selected", "Redraw Selected", {"choice": "selected", "player": player}),
        ])
        self.prompt["playerSide"] = player.side.name

    def state_dto(self, error: dict | None = None) -> dict:
        self._record_visual_changes()
        self._log_public_reveals()
        state = serialize_state(
            self.engine,
            human=self.human,
            asset_index=self.asset_index,
            prompt=self.prompt,
            log=self._log,
            log_events=self._log_events,
            mode=self.mode,
            error=error,
            game_over=self._game_over,
            reveal_all_hands=self.mode == "god" or self.debug_control_both,
            animation_events=self._animation_events,
        )
        state["seed"] = self.seed
        state["opponentAiDifficulty"] = self.opponent_ai_difficulty
        if self.challenge_metadata:
            state["aiChallenge"] = dict(self.challenge_metadata)
        state["debugControlBoth"] = self.debug_control_both
        state["seats"] = {"left": "P1", "right": "P2"}
        state["pendingAttack"] = self._pending_attack_payload()
        state["publicReveals"] = list(self._public_reveals)
        self._public_reveals.clear()
        self._animation_events.clear()
        return state

    def advice(self) -> dict[str, Any]:
        if self.prompt is None:
            return {
                "available": False,
                "code": "no_prompt",
                "message": "当前没有需要建议的操作。",
            }
        player = self._prompt_controller()
        if player is None:
            return {
                "available": False,
                "code": "unsupported_prompt",
                "promptId": self.prompt.get("id"),
                "message": "当前选择暂不支持 AI 建议。",
            }
        if not self._prompt_is_user_controlled():
            return {
                "available": False,
                "code": "not_user_turn",
                "promptId": self.prompt.get("id"),
                "message": "当前不是玩家操作时点。",
            }

        if self._last_advice and self._last_advice["promptId"] == self.prompt["id"]:
            return self._last_advice
        kind = self.prompt["kind"]
        option_id, redraw = self._high_advice_choice(player, kind)
        best = next((o for o in self.prompt["options"] if o["id"] == option_id), None)
        if best is None:
            return {
                "available": False,
                "code": "unsupported_prompt" if self._options else "no_options",
                "promptId": self.prompt["id"],
                "message": "当前选择暂不支持 AI 建议。",
            }
        self._last_advice = {
            "available": True,
            "promptId": self.prompt["id"],
            "kind": kind,
            "playerSide": player.side.name,
            "optionId": option_id,
            "label": best["label"],
            "message": f"建议：{best['label']}",
            "difficulty": "deep",
            "automatic": kind == "optional_effect",
        }
        if redraw:
            self._last_advice["redrawIids"] = redraw
        return self._last_advice

    def _advice_policy_for_player(self, player: Player) -> Any:
        # Keep the advisor's private view, RNG and attack plan separate from both players.
        seat = self.engine.state.players.index(player)
        if seat not in self._advice_policies:
            policy = self._policy_for_difficulty("deep", seed=self.seed + 1 + seat)
            bind = getattr(policy, "bind_deck", None)
            if bind is not None:
                bind(seat, *self._starting_decks[seat])
            self._advice_policies[seat] = policy
        return self._advice_policies[seat]

    def _high_advice_choice(self, player: Player, kind: str) -> tuple[str | None, list[int]]:
        if kind == "optional_effect":
            # Unattended play resolves these effects without a separate policy call.
            # The token template uses its printed amount when no count is supplied.
            if self.prompt.get("choiceKind") == "token_count":
                return f"count_{self.prompt['maximumTokenCount']}", []
            return "yes", []
        policy = self._advice_policy_for_player(player)
        values = list(self._options.values())
        if kind == "mulligan":
            redraw = [c.iid for c in policy.choose_mulligan(self.engine, player)]
            return ("redraw_selected" if redraw else "keep"), redraw
        if kind == "main_action":
            choice = policy.choose(self.engine)
        elif kind == "flash_action":
            choice = self._choose_flash_action(policy, player, values)
        elif kind == "attack_target" and self._attack is not None:
            choice = policy.choose_attack_target(self.engine, self._attack.attacker, values)
        elif kind == "blocker" and self._attack is not None:
            blockers = [card for card in values if card is not None]
            choice = policy.choose_blocker(self.engine, self._attack.attacker, blockers)
            if choice is None and self.prompt.get("mustBlock"):
                choice = self.engine.forced_blocker(self._attack.attacker, blockers)
        elif kind in {"effect_target", "force_base_choice", "blessing_base_replacement"}:
            target_kind = self.prompt.get("choiceKind") or (
                "ally_base" if kind == "blessing_base_replacement" else kind
            )
            targets = {
                key: value["card"] if kind == "force_base_choice" else value
                for key, value in self._options.items()
            }
            eligible = [target for target in targets.values() if target is not None]
            minimum = 0 if self.prompt.get("allowTargetRejection") else self.prompt.get("minimumTargetCount", 1)
            maximum = self.prompt.get("maximumTargetCount", 1)
            pending = self._pending_effect or {}
            if (kind == "effect_target" and pending.get("mode") in {
                    "main", "flash", "attack_deferred", "trigger_deferred"
            } and not pending.get("stage") and pending.get("effect") is not None
                    and isinstance(pending.get("source"), CardInstance)):
                # Deferred prompts must expose the same source as an unattended
                # cast or trigger. The active player may be following a planned sequence.
                source = pending["source"]
                ctx = pending.get("context") or Context(controller=source.owner, source=source)
                with self.engine.effect_target_context(source, pending["effect"], ctx):
                    selected = policy.choose_target(self.engine, target_kind, minimum, maximum, eligible)
            else:
                selected = policy.choose_target(self.engine, target_kind, minimum, maximum, eligible)
            target = selected[0] if selected else None
            return next((key for key, value in targets.items() if value is target), None), []
        else:
            return None, []
        for key, value in self._options.items():
            if value is choice or (isinstance(value, Action) and value == choice):
                return key, []
        return None, []

    def prompt_controller_side(self) -> str | None:
        player = self._prompt_controller()
        return None if player is None else player.side.name

    @staticmethod
    def _effect_target_skip_option_ids(prompt: dict[str, Any]) -> set[str]:
        return {
            str(option["id"])
            for option in prompt.get("options", [])
            if option.get("kind") == "effect_target_skip" and option.get("id") is not None
        }

    def validate_choice(
            self,
            prompt_id: str,
            option_id: str,
            payload: dict | None = None,
    ) -> dict[str, str] | None:
        prompt, options, _pending_side = self._prompt_record_for_id(prompt_id)
        if prompt is None or options is None:
            return {"code": "stale_prompt", "message": "Prompt is no longer active."}
        if option_id not in options:
            return {"code": "illegal_choice", "message": f"Unknown option {option_id}."}
        if payload is not None and not isinstance(payload, dict):
            return {"code": "invalid_payload", "message": "Choice payload must be an object."}

        body = dict(payload or {})
        kind = prompt["kind"]
        value = options[option_id]
        allowed_keys = {"promptId", "optionId"}
        if kind == "mulligan":
            allowed_keys.add("selectedCardIids")
        if kind == "effect_target":
            allowed_keys.add("selectedOptionIds")
        if isinstance(value, Action) and value.kind == "play_card":
            allowed_keys.add("paymentBaseIids")
        unknown_keys = sorted(set(body) - allowed_keys)
        if unknown_keys:
            return {
                "code": "invalid_payload",
                "message": f"Unknown choice payload field {unknown_keys[0]}.",
            }

        try:
            if kind == "mulligan" and "selectedCardIids" in body:
                raw_iids = body["selectedCardIids"]
                if not isinstance(raw_iids, list) or any(
                        isinstance(iid, bool) or not isinstance(iid, int)
                        for iid in raw_iids
                ):
                    raise IllegalActionError("selectedCardIids must be an integer list")
                if len(set(raw_iids)) != len(raw_iids):
                    raise IllegalActionError("selectedCardIids contains duplicates")
                player = value.get("player", self.human)
                hand_iids = {card.iid for card in player.hand}
                if any(iid not in hand_iids for iid in raw_iids):
                    raise IllegalActionError("mulligan card is not in hand")

            if kind == "effect_target":
                raw_ids = body.get("selectedOptionIds", [option_id])
                if not isinstance(raw_ids, list) or any(
                        not isinstance(selected_id, str) for selected_id in raw_ids
                ):
                    raise IllegalActionError("selectedOptionIds must be a string list")
                selected_ids = list(dict.fromkeys(raw_ids))
                if len(selected_ids) != len(raw_ids):
                    raise IllegalActionError("selectedOptionIds contains duplicates")
                if any(selected_id not in self._options for selected_id in selected_ids):
                    raise IllegalActionError("selected target is not legal")
                skip_option_ids = self._effect_target_skip_option_ids(prompt)
                selected_skip_ids = set(selected_ids).intersection(skip_option_ids)
                selected_skip_option = option_id in skip_option_ids or bool(selected_skip_ids)
                if selected_skip_option:
                    if (
                        not prompt.get("allowTargetRejection")
                        or option_id not in skip_option_ids
                        or (selected_skip_ids and selected_skip_ids != {option_id})
                        or any(selected_id != option_id for selected_id in selected_ids)
                    ):
                        raise IllegalActionError("this effect target choice cannot be skipped")
                else:
                    if not selected_ids:
                        raise IllegalActionError(
                            "an empty target selection requires the explicit skip option"
                        )
                    required_count = int(prompt.get("requiredTargetCount", 1))
                    minimum_count = int(prompt.get("minimumTargetCount", required_count))
                    maximum_count = int(prompt.get("maximumTargetCount", required_count))
                    if prompt.get("allowVariableTargetCount"):
                        valid_count = minimum_count <= len(selected_ids) <= maximum_count
                    else:
                        valid_count = len(selected_ids) == required_count
                    if not valid_count:
                        raise IllegalActionError("selected target count is not legal")

            if "paymentBaseIids" in body:
                raw_iids = body["paymentBaseIids"]
                if not isinstance(raw_iids, list) or any(
                        isinstance(iid, bool) or not isinstance(iid, int)
                        for iid in raw_iids
                ):
                    raise IllegalActionError("paymentBaseIids must be an integer list")
                if len(set(raw_iids)) != len(raw_iids):
                    raise IllegalActionError("paymentBaseIids contains duplicates")
                actor = self._prompt_controller()
                if actor is None or not isinstance(value, Action) or value.kind != "play_card":
                    raise IllegalActionError("payment selection is not valid for this choice")
                card = self.engine._find(actor.hand, int(value.payload["iid"]))
                self.engine._validate_payment_selection(
                    actor,
                    self.engine.effective_cost(actor, card),
                    raw_iids,
                    card,
                )
        except (IllegalActionError, KeyError, TypeError, ValueError) as exc:
            return {"code": "illegal_choice", "message": str(exc)}
        return None

    def surrender(self, player_side: str) -> dict:
        if self._game_over is not None:
            return self.state_dto({"code": "match_finished", "message": "Match already ended."})
        loser = next(
            (player for player in self.engine.state.players if player.side.name == player_side),
            None,
        )
        if loser is None:
            return self.state_dto({"code": "invalid_player", "message": "Unknown player side."})
        winner = next(player for player in self.engine.state.players if player is not loser)
        self._set_game_over(GameOver(winner=winner, reason=f"{loser.name} surrendered"))
        return self.state_dto()

    def choose(self, prompt_id: str, option_id: str, payload: dict | None = None) -> dict:
        validation_error = self.validate_choice(prompt_id, option_id, payload)
        if validation_error is not None:
            return self.state_dto(validation_error)
        prompt, options, pending_side = self._prompt_record_for_id(prompt_id)
        if prompt is None or options is None:
            return self.state_dto({"code": "stale_prompt", "message": "Prompt is no longer active."})
        kind = prompt["kind"]
        value = options[option_id]
        selected_effect_targets = None
        if kind == "effect_target":
            selected_ids = list(dict.fromkeys(
                str(option) for option in (payload or {}).get("selectedOptionIds", [option_id])
            ))
            skip_option_ids = self._effect_target_skip_option_ids(prompt)
            selected_skip_ids = set(selected_ids).intersection(skip_option_ids)
            selected_skip_option = option_id in skip_option_ids or bool(selected_skip_ids)
            if selected_skip_option:
                selected_effect_targets = []
            elif payload and "selectedOptionIds" in payload:
                required_count = int(prompt.get("requiredTargetCount", 1))
                minimum_count = int(prompt.get("minimumTargetCount", required_count))
                maximum_count = int(prompt.get("maximumTargetCount", required_count))
                if prompt.get("allowVariableTargetCount"):
                    valid_count = minimum_count <= len(selected_ids) <= maximum_count
                    count_message = (
                        f"Choose {minimum_count}-{maximum_count} targets."
                        if minimum_count != maximum_count
                        else f"Choose {maximum_count} targets."
                    )
                else:
                    valid_count = len(selected_ids) == required_count
                    count_message = f"Choose {required_count} targets."
                if not valid_count:
                    return self.state_dto({
                        "code": "illegal_choice",
                        "message": count_message,
                    })
                unknown = [selected_id for selected_id in selected_ids if selected_id not in self._options]
                if unknown:
                    return self.state_dto({
                        "code": "illegal_choice",
                        "message": f"Unknown option {unknown[0]}."
                    })
                selected_effect_targets = [self._options[selected_id] for selected_id in selected_ids]
        value = self._apply_choice_payload(value, payload)
        if pending_side is None:
            self._clear_prompt()
        else:
            self._pending_mulligans.pop(pending_side, None)
        try:
            if kind == "mulligan":
                player = value.get("player", self.human)
                if value["choice"] == "selected":
                    redraw_iids = (payload or {}).get("selectedCardIids", [])
                else:
                    redraw_iids = []
                selected_mulligan_cards = (
                    list(self.engine._mulligan_selection(player, redraw_iids))
                    if redraw_iids else []
                )
                self.engine.mulligan(player, redraw_iids=redraw_iids)
                if selected_mulligan_cards:
                    self._drain_ordered_engine_visual_events()
                    self._queue_animation_event({
                        "type": "shuffle",
                        "side": player.side.name,
                    })
                if pending_side is not None:
                    if self._pending_mulligans:
                        return self.state_dto()
                elif self.mode == "god" and not self.simultaneous_opening_mulligan and player is self.engine.state.players[0]:
                    self._prompt_mulligan(self.engine.state.players[1])
                    return self.state_dto()
                self._safe_begin_turn()
                self._advance_after_user_choice(limit=200)
            elif kind == "main_action":
                self._perform_action(value, actor=self.engine.state.active)
                self._advance_after_user_choice(limit=200)
            elif kind == "attack_target":
                self._declare_attack(self._attack.attacker, value)
                self._advance_after_user_choice(limit=200)
            elif kind == "flash_action":
                self._apply_flash_choice(self._attack.priority, value)
                self._advance_after_user_choice(limit=200)
            elif kind == "blocker":
                self._resolve_blocker(value)
                self._advance_after_user_choice(limit=200)
            elif kind == "effect_target":
                self._finish_pending_effect(selected_effect_targets if selected_effect_targets is not None else value)
                self._advance_after_user_choice(limit=200)
            elif kind == "optional_effect":
                if isinstance(value, dict) and "tokenCount" in value:
                    self._finish_optional_effect(token_count=value["tokenCount"])
                else:
                    self._finish_optional_effect(bool(value.get("useEffect")))
                self._advance_after_user_choice(limit=200)
            elif kind == "force_base_choice":
                self._finish_force_base_choice(value)
                self._advance_after_user_choice(limit=200)
            elif kind == "blessing_base_replacement":
                self._finish_blessing_base_replacement(value)
                self._advance_after_user_choice(limit=200)
        except GameOver as exc:
            self._set_game_over(exc)
        except IllegalActionError as exc:
            return self.state_dto({"code": "illegal_action", "message": str(exc)})
        return self.state_dto()

    def _apply_choice_payload(self, value: Any, payload: dict | None) -> Any:
        if not isinstance(value, Action) or not payload:
            return value
        if "paymentBaseIids" not in payload:
            return value
        return Action(
            kind=value.kind,
            payload={
                **value.payload,
                "payment_base_iids": [int(iid) for iid in payload["paymentBaseIids"]],
            },
        )

    def auto_step(self, limit: int = 1) -> dict:
        if self.mode in USER_CONTROLLED_MODES and self.prompt is not None:
            return self.state_dto()
        try:
            self._advance_until_prompt(limit=limit, visual_step=True)
        except GameOver as exc:
            self._set_game_over(exc)
        return self.state_dto()

    def _advance_after_user_choice(self, limit: int) -> None:
        if self._should_wait_for_uncontrolled_auto_step():
            return
        self._advance_until_prompt(limit=limit)

    def _should_wait_for_uncontrolled_auto_step(self) -> bool:
        if self.mode != "human-vs-ai" or self._game_over is not None or self.prompt is not None:
            return False
        if self._attack is not None:
            flow = self._attack
            flow.attacker = self.engine.latest_morph_successor(flow.attacker) or flow.attacker
            if flow.blocker is not None:
                flow.blocker = self.engine.latest_morph_successor(flow.blocker)
            if flow.blocker is not None:
                return False
            if flow.attacker.area is not AreaType.FIELD:
                return False
            if self._is_user_controlled(flow.attacker.owner):
                return False
            if flow.passes < 2:
                legal = self.engine.legal_flash_actions(flow.priority)
                if self._should_prompt_flash_action(flow.priority, legal):
                    return False
                return not self._is_user_controlled(flow.priority)
            defender = self.engine.state.opponent
            if self._is_user_controlled(defender) and self.engine.legal_blockers(flow.attacker):
                return False
            return not self._is_user_controlled(defender)
        return not self._is_user_controlled(self.engine.state.active)

    def _advance_until_prompt(self, limit: int, *, visual_step: bool = False) -> None:
        steps = 0
        while steps < limit and self._game_over is None and self.prompt is None:
            steps += 1
            if self._drain_or_prompt_blessing_returns():
                return
            if self._drain_or_prompt_force_base_choices():
                return
            if self.engine.has_pending_end_turn:
                before = self._visual_state_snapshot()
                self.engine.triggers.resolve_all()
                if self.prompt is None:
                    self.engine.continue_end_turn()
                self._record_visual_changes(before)
                if self.prompt is not None:
                    return
                if self.engine.has_pending_end_turn:
                    continue
            if self.engine.has_pending_standby:
                before = self._visual_state_snapshot()
                self.engine.triggers.resolve_all()
                if self.prompt is None:
                    self.engine.continue_standby()
                self._record_visual_changes(before)
                if self.prompt is not None:
                    return
                if self.engine.has_pending_standby:
                    continue
            if self._attack is not None:
                self._continue_attack_flow(single_step=visual_step)
                continue
            active = self.engine.state.active
            if self._is_user_controlled(active):
                self._prompt_main_action()
                return

            action = self.engine.policy_for(active).choose(self.engine)
            self._perform_action(action, actor=active, continue_uncontrolled_attack=not visual_step)
            if (
                self.prompt is None
                and self._game_over is None
                and self._attack is None
                and not self.engine.has_pending_end_turn
                and not self.engine.has_pending_standby
                and self._is_user_controlled(self.engine.state.active)
            ):
                self._prompt_main_action()
                return

    def _phase_resolution_pending(self) -> bool:
        """Choices removed from the trigger queue still belong to their phase."""
        return bool(
            (self.prompt is not None and self.prompt.get("kind") != "main_action")
            or self._pending_effect is not None
            or self.engine.pending_blessing_returns
            or self.engine.pending_force_base_choices
        )

    def _prompt_main_action(self) -> None:
        options = []
        for index, action in enumerate(self.engine.legal_actions()):
            options.append((f"a{index}", self._action_label(action), action, self._action_meta(action)))
        self._set_prompt("main_action", f"{self.engine.state.active.name}: choose action", options)
        self.prompt["playerSide"] = self.engine.state.active.side.name

    def _perform_action(self, action: Action, actor: Player, *, continue_uncontrolled_attack: bool = True) -> None:
        if action.kind == "move_card" and self._is_user_controlled(actor):
            direction = action.payload.get("direction")
            if direction == "field_to_base":
                moving = self.engine._find(actor.field, action.payload["iid"])
                replacements_needed = max(
                    0,
                    len(actor.base) + 1 + len(moving.blessings) - BASE_CAP,
                )
                action_replacements = 1 if action.payload.get("replace_base_iid") is not None else 0
                additional_replacements = replacements_needed - action_replacements
                if additional_replacements > 0:
                    excluded = []
                    if action.payload.get("replace_base_iid") is not None:
                        excluded.append(
                            self.engine._find(actor.base, action.payload["replace_base_iid"])
                        )
                    self._pending_effect = {
                        "mode": "main",
                        "stage": "blessing_return_replacement",
                        "action": action,
                        "player": actor,
                    }
                    self._prompt_effect_target(
                        actor,
                        "ally_base",
                        action,
                        additional_replacements,
                        source_ci=moving,
                        excluded_targets=excluded,
                    )
                    return
        if action.kind == "attack":
            attacker = self.engine._find(actor.field, action.payload["attacker_iid"])
            if self._is_user_controlled(actor):
                self._prompt_attack_target(attacker)
            else:
                targets = self.engine.legal_attack_targets(attacker)
                target = self.engine.policy_for(actor).choose_attack_target(self.engine, attacker, targets)
                self._declare_attack(attacker, target)
                if continue_uncontrolled_attack:
                    self._continue_attack_flow()
            return
        if action.kind == "play_card" and self._is_user_controlled(actor):
            post_draw_discard_effect = self._post_draw_discard_effect_for_action(action, actor)
            if post_draw_discard_effect is not None:
                self._begin_post_draw_discard_effect(actor, action, post_draw_discard_effect)
                return
            effect = self._targeted_effect_for_action(action, actor)
            source = self._play_action_card(actor, action)
            if (
                isinstance(effect, EffectSpec)
                and effect.pre_target_fn is not None
                and source.card.type is CardType.MAGIC
                and effect.timing is EffectTiming.ON_CAST_MAGIC
            ):
                self._begin_pre_target_effect(actor, action, effect)
                return
            if effect is not None:
                sequence = self._custom_source_effect_sequence(
                    source,
                    effect,
                    Context(controller=actor, source=source),
                )
                if sequence:
                    if source.card.type is CardType.F_MINION:
                        self._begin_deferred_play_effect(actor, action, "main")
                        return
                    self._pending_effect = {
                        "mode": "main",
                        "stage": "source_sequence",
                        "target_sequence": sequence,
                        "target_sequence_index": 0,
                        "first_targets": [],
                        "action": action,
                        "player": actor,
                        "source": source,
                        "effect": effect,
                    }
                    self._prompt_effect_target(
                        actor,
                        sequence[0],
                        action,
                        1,
                        effect=effect,
                        source_ci=source,
                    )
                    return
        if (action.kind == "play_card"
                and self._is_user_controlled(actor)
                and self._action_needs_effect_target(action, actor)):
            effect = self._targeted_effect_for_action(action, actor)
            source = self._play_action_card(actor, action)
            if source.card.type is CardType.F_MINION:
                self._begin_deferred_play_effect(actor, action, "main")
                return
            kind = self._target_kind_for_action(action, actor)
            chooser = self._other_player(actor) if effect.params.get("target_chooser") == "opponent" else actor
            eligible = (
                self._eligible_targets(chooser, kind, action, effect, source_ci=source)
                if kind is not None
                else []
            )
            look_window = self._revealed_cards_for_effect(actor, kind) if kind is not None else []
            if kind is not None and (eligible or look_window):
                target_count = self._target_count_for_action(action, actor)
                self._pending_effect = {
                    "mode": "main",
                    "action": action,
                    "player": actor,
                    "effect": effect,
                    "source": source,
                    "target_chooser": chooser,
                }
                self._prompt_effect_target(
                    chooser,
                    kind,
                    action,
                    target_count,
                    effect=effect,
                    source_ci=source,
                )
                return
            followup_kind = effect.params.get("followup_target_kind") if isinstance(effect, EffectSpec) else None
            if followup_kind and not effect.optional:
                followup_count = self._followup_target_count(actor, effect)
                followup_eligible = self._eligible_targets(
                    actor, str(followup_kind), action, None, source_ci=source
                )
                if followup_eligible and followup_count > 0:
                    self._pending_effect = {
                        "mode": "main",
                        "stage": "followup_target",
                        "first_targets": [],
                        "action": action,
                        "player": actor,
                        "effect": effect,
                        "source": source,
                    }
                    self._prompt_effect_target(
                        actor,
                        str(followup_kind),
                        action,
                        min(followup_count, len(followup_eligible)),
                        source_ci=source,
                    )
                    return
        if action.kind == "play_card" and self._is_user_controlled(actor):
            effect = self._play_resolution_prompt_effect_for_action(action, actor)
            if effect is not None:
                self._begin_deferred_play_resolution_prompt(actor, action, "main", effect)
                return
        label = self._action_label(action)
        event = self._action_log_event(actor, action, label)
        before = self._visual_state_snapshot()
        self.engine.apply(action)
        self._record_visual_changes(before)
        self._log_event(f"{actor.name}: {label}", event)
        self._log_public_reveals()

    def _prompt_attack_target(self, attacker: CardInstance) -> None:
        self._attack = _AttackFlow(attacker=attacker, target=None, priority=self.engine.state.active)
        options = []
        for index, target in enumerate(self.engine.legal_attack_targets(attacker)):
            options.append((f"t{index}", self._target_label(target), target, self._target_meta(target)))
        self._set_prompt("attack_target", f"Choose target for {attacker.card.name_jp}", options)
        self.prompt["playerSide"] = attacker.owner.side.name

    def _declare_attack(self, attacker: CardInstance, target: AttackTarget) -> None:
        before = self._visual_state_snapshot()
        effect = self._targeted_effect_for_card(attacker.card, EffectTiming.ON_ATTACK)
        context = Context(controller=attacker.owner, source=attacker, target=target.ref)
        if effect is not None and effect.condition is not None:
            if not effect.condition(attacker, self.engine.state, context):
                effect = None
        effect_kind = (
            self._resolve_effect_target_kind(attacker, effect, context)
            if effect is not None
            else TARGETED_ATTACK_CARD_KINDS.get(attacker.card.id)
        )
        attack_target_count = (
            self._target_count_for_effect(attacker.owner, effect, source_ci=attacker)
            if effect is not None
            else 1
        )
        defer_attack_effect = (
            self._is_user_controlled(attacker.owner)
            and effect_kind is not None
            and attack_target_count > 0
            and bool(self._eligible_targets(attacker.owner, effect_kind, None, effect, source_ci=attacker))
        )
        self.engine.declare_attack(attacker, target, resolve_triggers=False)
        self._queue_attack_animation_event(attacker, target)
        if not defer_attack_effect:
            self.engine.triggers.resolve_all()
        self._record_visual_changes(before)
        resolved_attacker = self.engine.latest_morph_successor(attacker) or attacker
        self._attack = _AttackFlow(
            attacker=resolved_attacker,
            target=target,
            priority=self.engine.state.opponent,
            passes=0,
        )
        self.engine._flash_ctx = ("attack", resolved_attacker, target)
        self._log_event(f"{resolved_attacker.owner.name}: attack {self._target_label(target)}", {
            "type": "attack_target",
            "actorName": resolved_attacker.owner.name,
            "actorSide": resolved_attacker.owner.side.name,
            "attacker": self._card_log_payload(resolved_attacker),
            "target": self._target_log_payload(target),
        })
        if defer_attack_effect:
            target_count = self._target_count_for_effect(attacker.owner, effect, source_ci=attacker)
            self._pending_effect = {"mode": "attack_deferred", "player": attacker.owner, "effect": effect, "source": attacker}
            self._prompt_effect_target(
                attacker.owner,
                effect_kind,
                None,
                attack_target_count,
                effect=effect,
                source_ci=attacker,
            )

    def _continue_attack_flow(self, *, single_step: bool = False) -> None:
        while self._attack is not None and self.prompt is None:
            if self._drain_or_prompt_blessing_returns():
                return
            flow = self._attack
            flow.attacker = self.engine.latest_morph_successor(flow.attacker) or flow.attacker
            if flow.blocker is not None:
                flow.blocker = self.engine.latest_morph_successor(flow.blocker)
            if flow.blocker is not None:
                self._finish_blocker(flow.blocker)
                return
            if flow.attacker.area is not AreaType.FIELD:
                self.engine._clear_battle_effects()
                self.engine._flash_ctx = None
                self._attack = None
                return
            if flow.passes < 2:
                legal = self.engine.legal_flash_actions(flow.priority)
                if self._should_prompt_flash_action(flow.priority, legal):
                    self._prompt_flash_action(legal)
                    return
                action = self._choose_flash_action(self.engine.policy_for(flow.priority), flow.priority, legal)
                self._apply_flash_choice(flow.priority, action)
                if single_step:
                    return
                continue
            blockers = self.engine.legal_blockers(flow.attacker)
            defender = self.engine.state.opponent
            blocker_choices = self.engine.required_blockers(flow.attacker, blockers) or blockers
            must_block = not self.engine.can_decline_block(flow.attacker, blockers)
            if self._is_user_controlled(defender) and blocker_choices:
                self._prompt_blocker(blocker_choices, must_block=must_block)
                return
            blocker = self.engine.policy_for(defender).choose_blocker(self.engine, flow.attacker, blocker_choices)
            if blocker is None and must_block:
                blocker = self.engine.forced_blocker(flow.attacker, blockers)
            self._resolve_blocker(blocker)

    def _choose_flash_action(self, policy: Any, player: Player, legal: list[Action]) -> Action:
        had_flash_priority = hasattr(self.engine, "_current_flash_priority")
        previous_flash_priority = getattr(self.engine, "_current_flash_priority", None)
        self.engine._current_flash_priority = player
        try:
            return policy.choose_flash(self.engine, legal)
        finally:
            if had_flash_priority:
                self.engine._current_flash_priority = previous_flash_priority
            elif hasattr(self.engine, "_current_flash_priority"):
                delattr(self.engine, "_current_flash_priority")

    def _should_prompt_flash_action(self, player: Player, legal: list[Action]) -> bool:
        if not self._is_user_controlled(player):
            return False
        return any(action.kind == "flash_pass" for action in legal)

    def _prompt_flash_action(self, legal: list[Action]) -> None:
        self._queue_animation_event({
            "type": "phase",
            "phase": "flash",
            "side": self._attack.priority.side.name,
        })
        options = []
        for index, action in enumerate(legal):
            options.append((f"f{index}", self._action_label(action), action, self._action_meta(action)))
        self._set_prompt("flash_action", f"{self._attack.priority.name}: Flash timing", options)
        self.prompt["playerSide"] = self._attack.priority.side.name

    def _apply_flash_choice(self, player: Player, action: Action) -> None:
        if (action.kind == "play_card"
                and self._is_user_controlled(player)
                and self._action_needs_effect_target(action, player)):
            effect = self._targeted_effect_for_action(action, player)
            source = self._play_action_card(player, action)
            if source.card.type is CardType.F_MINION:
                self._begin_deferred_play_effect(player, action, "flash")
                return
            kind = self._target_kind_for_action(action, player)
            chooser = self._other_player(player) if effect.params.get("target_chooser") == "opponent" else player
            eligible = (
                self._eligible_targets(chooser, kind, action, effect, source_ci=source)
                if kind is not None
                else []
            )
            look_window = self._revealed_cards_for_effect(player, kind) if kind is not None else []
            if kind is not None and (eligible or look_window):
                target_count = self._target_count_for_action(action, player)
                self._pending_effect = {
                    "mode": "flash",
                    "action": action,
                    "player": player,
                    "effect": effect,
                    "source": source,
                    "target_chooser": chooser,
                }
                self._prompt_effect_target(
                    chooser,
                    kind,
                    action,
                    target_count,
                    effect=effect,
                    source_ci=source,
                )
                return
            followup_kind = effect.params.get("followup_target_kind") if isinstance(effect, EffectSpec) else None
            if followup_kind:
                followup_count = self._followup_target_count(player, effect)
                followup_eligible = self._eligible_targets(
                    player, str(followup_kind), action, None, source_ci=source
                )
                if followup_eligible and followup_count > 0:
                    self._pending_effect = {
                        "mode": "flash",
                        "stage": "followup_target",
                        "first_targets": [],
                        "action": action,
                        "player": player,
                        "effect": effect,
                        "source": source,
                    }
                    self._prompt_effect_target(
                        player,
                        str(followup_kind),
                        action,
                        min(followup_count, len(followup_eligible)),
                        source_ci=source,
                    )
                    return
        if action.kind == "play_card" and self._is_user_controlled(player):
            effect = self._play_resolution_prompt_effect_for_action(action, player)
            if effect is not None:
                self._begin_deferred_play_resolution_prompt(player, action, "flash", effect)
                return
        label = self._action_label(action)
        event = self._action_log_event(player, action, label)
        before = self._visual_state_snapshot()
        result = self.engine.apply_flash_action(player, action)
        self._record_visual_changes(before)
        if result == "pass":
            self._attack.passes += 1
        else:
            self._attack.passes = 0
        self._attack.priority = self._other_player(player)
        self._log_event(f"{player.name}: {label}", event)
        self._log_public_reveals()

    def _prompt_blocker(self, blockers: list[CardInstance], *, must_block: bool = False) -> None:
        self._queue_animation_event({
            "type": "phase",
            "phase": "block",
            "side": self.engine.state.opponent.side.name,
        })
        options = [] if must_block else [("none", "No block", None, {"kind": "no_block"})]
        for index, blocker in enumerate(blockers):
            options.append((
                f"b{index}",
                blocker.card.name_jp,
                blocker,
                {"kind": "blocker", "cardIid": blocker.iid},
            ))
        self._set_prompt("blocker", "Choose blocker", options)
        self.prompt["playerSide"] = self.engine.state.opponent.side.name
        self.prompt["mustBlock"] = bool(must_block)

    def _resolve_blocker(self, blocker: CardInstance | None) -> None:
        flow = self._attack
        flow.attacker = self.engine.latest_morph_successor(flow.attacker) or flow.attacker
        before = self._visual_state_snapshot()
        resolved_blocker = self.engine.declare_block(flow.attacker, flow.target, blocker)
        flow.attacker = self.engine.latest_morph_successor(flow.attacker) or flow.attacker
        flow.blocker = self.engine.latest_morph_successor(resolved_blocker) if resolved_blocker is not None else None
        self._record_visual_changes(before)
        if self.prompt is None:
            self._finish_blocker(flow.blocker)

    def _finish_blocker(self, blocker: CardInstance | None) -> None:
        flow = self._attack
        flow.attacker = self.engine.latest_morph_successor(flow.attacker) or flow.attacker
        blocker = self.engine.latest_morph_successor(blocker) if blocker is not None else None
        before = self._visual_state_snapshot()
        if (blocker is not None and blocker.area is AreaType.FIELD
                and flow.attacker.area is AreaType.FIELD):
            self._queue_block_animation_event(flow.attacker, blocker)
        battle = self.engine.resolve_attack_after_flash(flow.attacker, flow.target, blocker, block_declared=True)
        flow.attacker = self.engine.latest_morph_successor(flow.attacker) or flow.attacker
        blocker = self.engine.latest_morph_successor(blocker) if blocker is not None else None
        self._record_visual_changes(before)
        self.engine._flash_ctx = None
        self._attack = None
        label = "no block" if blocker is None else blocker.card.name_jp
        event = {
            "type": "block",
            "blocker": self._card_log_payload(blocker),
            "blocked": blocker is not None,
        }
        if battle is not None:
            event["attacker"] = self._card_log_payload(flow.attacker)
            event["battle"] = battle
        self._log_event(f"Block: {label}", event)

    def _drain_or_prompt_force_base_choices(self) -> bool:
        while self.engine.pending_force_base_choices and self.prompt is None:
            fi = self.engine.pending_force_base_choices[0]
            if self._is_user_controlled(fi.owner):
                self._prompt_force_base_choice(fi)
                return True
            replace_base_iid = None
            if (
                self.engine.eligible_force_base_choices(fi.owner)
                and len(fi.owner.base) >= BASE_CAP
            ):
                replace_base_iid = self.engine.choose_base_replacement_iid(fi.owner)
            chosen = self.engine.resolve_force_base_choice(fi, None, replace_base_iid)
            label = "no B-Minion" if chosen is None else chosen.card.name_jp
            self._log_event(f"{fi.owner.name}: {fi.force.name_jp} placed {label}", {
                "type": "force_base_choice",
                "actorName": fi.owner.name,
                "actorSide": fi.owner.side.name,
                "force": self._force_log_payload(fi),
                "card": self._card_log_payload(chosen),
            })
        return self.prompt is not None

    def _drain_or_prompt_blessing_returns(self) -> bool:
        while self.engine.pending_blessing_returns and self.prompt is None:
            host, mana = self.engine.pending_blessing_returns[0]
            owner = mana.owner
            if self._is_user_controlled(owner):
                options = [
                    (
                        f"br{index}",
                        card.card.name_jp,
                        card,
                        {
                            "kind": "base_replacement",
                            "iid": mana.iid,
                            "replace_base_iid": card.iid,
                        },
                    )
                    for index, card in enumerate(owner.base)
                ]
                self._set_prompt(
                    "blessing_base_replacement",
                    "Choose base card replaced by returning Bless mana",
                    options,
                )
                self.prompt["playerSide"] = owner.side.name
                self.prompt["card"] = serialize_card(self.engine, mana, self.asset_index)
                return True
            selected = self.engine.policy_for(owner).choose_target(
                self.engine,
                "ally_base",
                1,
                1,
                list(owner.base),
            )
            if not selected:
                raise IllegalActionError(
                    "Bless mana returning to a full base requires a replacement"
                )
            self.engine.resolve_blessing_base_choice(host, mana, selected[0])
        return self.prompt is not None

    def _finish_blessing_base_replacement(self, replacement: CardInstance) -> None:
        if not isinstance(replacement, CardInstance):
            raise IllegalActionError("choose a base card to replace")
        host, mana = self.engine.pending_blessing_returns[0]
        before = self._visual_state_snapshot()
        self.engine.resolve_blessing_base_choice(host, mana, replacement)
        self._record_visual_changes(before)
        self._log_event(
            f"{mana.owner.name}: replaced {replacement.card.name_jp} for returning Bless mana",
            {
                "type": "base_replacement",
                "actorName": mana.owner.name,
                "actorSide": mana.owner.side.name,
                "card": self._card_log_payload(mana),
                "replaced": self._card_log_payload(replacement),
            },
        )

    def _prompt_force_base_choice(self, fi: ForceInstance) -> None:
        options = []
        for index, card in enumerate(self.engine.eligible_force_base_choices(fi.owner)):
            options.append((
                f"fb{index}",
                card.card.name_jp,
                {"force": fi, "card": card},
                {
                    "kind": "force_base_choice",
                    "cardIid": card.iid,
                    "cardId": card.card.id,
                    "nameJp": card.card.name_jp,
                    "type": card.card.type.value,
                    "bp": card.card.bp,
                    "dp": card.card.dp,
                    "assetUrl": self.asset_index.asset_url(card.card.id),
                    "ownerSide": fi.owner.side.name,
                },
            ))
        self._set_prompt(
            "force_base_choice",
            f"{fi.owner.name}: choose a Base Minion for {fi.force.name_jp}",
            options,
        )
        self.prompt["playerSide"] = fi.owner.side.name

    def _finish_force_base_choice(self, value: dict[str, Any]) -> None:
        fi = value["force"]
        card = value["card"]
        if len(fi.owner.base) >= BASE_CAP:
            self._pending_effect = {
                "mode": "force_base",
                "player": fi.owner,
                "force": fi,
                "card": card,
            }
            self._prompt_effect_target(fi.owner, "ally_base", None, 1)
            return
        self._apply_force_base_choice(fi, card, None)

    def _apply_force_base_choice(
        self,
        fi: ForceInstance,
        card: CardInstance,
        replace_base_iid: int | None,
    ) -> None:
        before = self._visual_state_snapshot()
        chosen = self.engine.resolve_force_base_choice(fi, card.iid, replace_base_iid)
        self._record_visual_changes(before)
        self._log_event(f"{fi.owner.name}: {fi.force.name_jp} placed {chosen.card.name_jp}", {
            "type": "force_base_choice",
            "actorName": fi.owner.name,
            "actorSide": fi.owner.side.name,
            "force": self._force_log_payload(fi),
            "card": self._card_log_payload(chosen),
        })

    def _pending_effect_source(self, pending: dict[str, Any]) -> CardInstance | None:
        source = pending.get("source")
        if isinstance(source, CardInstance):
            return source
        action = pending.get("action")
        player = pending.get("player")
        if isinstance(action, Action) and isinstance(player, Player):
            try:
                return self._play_action_card(player, action)
            except IllegalActionError:
                return None
        return None

    def _optional_followup_target_kind(self, pending: dict[str, Any]) -> str | None:
        effect = pending.get("effect")
        if not isinstance(effect, EffectSpec):
            return None
        kind = effect.params.get("optional_followup_target_kind")
        return str(kind) if kind else None

    def _mandatory_followup_target_kind(self, pending: dict[str, Any]) -> str | None:
        effect = pending.get("effect")
        if not isinstance(effect, EffectSpec):
            return None
        kind = effect.params.get("followup_target_kind")
        return str(kind) if kind else None

    def _optional_followup_excluded_targets(self, pending: dict[str, Any]) -> list[Any]:
        effect = pending.get("effect")
        if not isinstance(effect, EffectSpec):
            return []
        if not effect.params.get("optional_followup_exclude_first_targets"):
            return []
        return list(pending.get("first_targets") or [])

    def _followup_excluded_targets(self, pending: dict[str, Any]) -> list[Any]:
        effect = pending.get("effect")
        if not isinstance(effect, EffectSpec):
            return []
        if not effect.params.get("followup_exclude_first_targets"):
            return []
        return list(pending.get("first_targets") or [])

    def _exclude_followup_protected_targets(
            self,
            targets: list[Any],
            effect: EffectSpec | None,
            source: CardInstance | None,
    ) -> list[Any]:
        operation = effect.params.get("followup_protection_operation") if isinstance(effect, EffectSpec) else None
        if not isinstance(operation, str) or not operation or source is None:
            return list(targets)
        return [
            target for target in targets
            if not isinstance(target, CardInstance)
            or not self.engine.is_protected_from_card_effect(
                target,
                source=source,
                operation=operation,
            )
        ]

    def _extra_targets_if_own_color_race(self, player: Player, effect: EffectSpec | None) -> int:
        if effect is None:
            return 0
        spec = effect.params.get("extra_targets_if_own_color_race")
        if not isinstance(spec, dict):
            return 0
        color_value = spec.get("color")
        race = spec.get("race")
        wanted = Color[str(color_value)] if color_value is not None and not isinstance(color_value, Color) else color_value
        if wanted is None:
            return 0
        for ci in player.field:
            if race and race not in ci.card.race_jp:
                continue
            if self._card_is_color(ci.card, wanted):
                return 1
        return 0

    def _followup_target_count(self, player: Player, effect: EffectSpec) -> int:
        base = int(effect.params.get("followup_max_targets", 1))
        return max(0, base + self._extra_targets_if_own_color_race(player, effect))

    def _effect_needs_mana_color_choice(self, pending: dict[str, Any]) -> bool:
        effect = pending.get("effect")
        return isinstance(effect, EffectSpec) and bool(effect.params.get("choose_mana_color"))

    def _prompt_mana_color_choice(self, player: Player, source: CardInstance | None, effect: EffectSpec | None) -> None:
        allowed_raw = effect.params.get("allowed_mana_colors") if effect is not None else None
        allowed_colors: set[Color] | None = None
        if allowed_raw is not None:
            allowed_colors = {
                color if isinstance(color, Color) else Color[str(color).upper()]
                for color in allowed_raw
            }
        color_choices = [
            color for color in MANA_COLOR_CHOICES
            if allowed_colors is None or color in allowed_colors
        ]
        if not color_choices:
            raise ValueError(f"allowed_mana_colors produced no choices: {allowed_raw!r}")
        options = [
            (
                f"color_{color.name.lower()}",
                color.name.title(),
                color,
                {
                    "kind": "effect_target",
                    "targetKind": "mana_color",
                    "nameJp": color.name.title(),
                    "type": "mana_color",
                    "manaColor": color.name,
                    "ownerSide": player.side.name,
                },
            )
            for color in color_choices
        ]
        self._set_prompt("effect_target", "Choose mana color", options)
        self.prompt["choiceKind"] = "mana_color"
        self.prompt["playerSide"] = player.side.name
        self.prompt["requiredTargetCount"] = 1
        self.prompt["minimumTargetCount"] = 1
        self.prompt["maximumTargetCount"] = 1
        self.prompt["allowVariableTargetCount"] = False
        if source is not None:
            self.prompt["card"] = serialize_card(self.engine, source, self.asset_index)
            if effect is not None:
                fields = self._effect_text_fields(source, effect, Context(controller=player, source=source))
                if fields:
                    self.prompt.update(fields)

    def _defer_trigger_choice(self, pending: Any) -> bool | None:
        if self.prompt is not None:
            return None
        effect = getattr(pending, "trigger", None)
        source = getattr(pending, "instance", None)
        if not isinstance(effect, EffectSpec) or not isinstance(source, CardInstance):
            return False
        prompted = self._prompted_trigger_resolution
        if prompted is not None and prompted[0] is source and prompted[1] is effect:
            self._prompted_trigger_resolution = None
            return False
        player = source.owner
        if (effect.template_id == "move_to_base_targets" and effect.params.get("all_targets")
                and effect.target_kind == "enemy_minion"):
            targets = self.engine.select_target(player, effect.target_kind, source=source, all_targets=True)
            if effect.params.get("lowest_cost") or effect.params.get("highest_cost"):
                from zz.effects import effect_target_filter

                predicate = effect_target_filter(self.engine, effect, source=source)
                targets = [target for target in targets if predicate(target)]
            groups = self._base_replacement_groups_for_effect(player, {"effect": effect}, targets)
            if groups and self._is_user_controlled(groups[0][0]):
                owner, count = groups[0]
                self.engine._announce_effect_event(source, effect, pending.context)
                self._pending_effect = {
                    "mode": "trigger_deferred", "stage": "base_replacement",
                    "player": player, "source": source, "effect": effect, "context": pending.context,
                }
                self._prompt_effect_target(owner, "ally_base", None, count, source_ci=source)
                return True
        chooser = (self._other_player(player)
                   if self._effect_needs_target_choice(effect) and effect.params.get("target_chooser") == "opponent"
                   else player)
        if not self._is_user_controlled(chooser):
            return False
        self.engine._announce_effect_event(source, effect, pending.context)
        if not effect.optional and effect.pre_target_fn is not None:
            before_pre_target = self._visual_state_snapshot()
            self.engine._run_pre_target_effect(effect, source, pending.context)
            self._record_visual_changes(before_pre_target)
        sequence = self._custom_source_effect_sequence(source, effect, pending.context)
        if sequence:
            self._pending_effect = {
                "mode": "trigger_deferred", "stage": "source_sequence",
                "target_sequence": sequence, "target_sequence_index": 0,
                "first_targets": [], "player": player, "source": source,
                "effect": effect, "context": pending.context,
            }
            self._prompt_effect_target(player, sequence[0], None, 1, effect=effect, source_ci=source)
            return True
        custom_kind = self._custom_trigger_choice_kind(source, effect, pending.context)
        if custom_kind is not None:
            eligible = self._eligible_targets(player, custom_kind, None, effect, source_ci=source)
            if not eligible:
                return False
            self._pending_effect = {
                "mode": "trigger_deferred",
                "player": player,
                "source": source,
                "effect": effect,
                "context": pending.context,
            }
            self._prompt_effect_target(player, custom_kind, None, 1, effect=effect, source_ci=source)
            return True
        if effect.optional and not self._effect_needs_target_choice(effect):
            self._pending_effect = {
                "mode": "trigger_deferred",
                "player": player,
                "source": source,
                "effect": effect,
                "context": pending.context,
            }
            self._prompt_optional_effect(player, source, effect)
            return True
        if not self._effect_needs_target_choice(effect):
            if effect.params.get("choose_mana_color"):
                self._pending_effect = {
                    "mode": "trigger_deferred", "stage": "mana_color_choice",
                    "first_targets": [], "player": player, "source": source,
                    "effect": effect, "context": pending.context,
                }
                self._prompt_mana_color_choice(player, source, effect)
                return True
            replacement_count = self._field_replacements_needed_for_effect(player, {"effect": effect}, [])
            replacement_kind = "ally_minion"
            replacement_stage = "field_replacement"
            if replacement_count <= 0:
                generated_base_count = self._generated_base_replacement_count(player, effect)
                if generated_base_count > 0:
                    replacement_count = generated_base_count
                    replacement_kind = "ally_base"
                    replacement_stage = "base_replacement"
            replacement_player = self._field_replacement_player(
                player,
                {"effect": effect, "source": source},
            )
            if replacement_count <= 0 or not self._is_user_controlled(replacement_player):
                return False
            self._pending_effect = {
                "mode": "trigger_deferred",
                "stage": replacement_stage,
                "player": player,
                "source": source,
                "effect": effect,
                "context": pending.context,
                "first_targets": [],
                "field_replacement_targets": [],
                "base_replacement_targets": [],
            }
            self._prompt_effect_target(
                replacement_player,
                replacement_kind,
                None,
                replacement_count,
                effect=effect,
                source_ci=source,
            )
            return True
        kind = self._resolve_effect_target_kind(source, effect, pending.context)
        eligible = self._eligible_targets(chooser, kind, None, effect, source_ci=source) if kind else []
        look_window = self._revealed_cards_for_effect(player, kind) if kind else []
        if kind is None or (not eligible and not look_window):
            if self._defer_generated_base_replacement(
                "trigger_deferred", player, source, effect, pending.context,
            ):
                return True
            return False
        target_count = min(
            self._target_count_for_effect(player, effect, source_ci=source),
            len(eligible),
        ) if eligible else 1
        if target_count <= 0:
            return False
        self._pending_effect = {
            "mode": "trigger_deferred",
            "player": player,
            "source": source,
            "effect": effect,
            "context": pending.context,
            "target_chooser": chooser,
        }
        self._prompt_effect_target(chooser, kind, None, target_count, effect=effect, source_ci=source)
        return True

    def _custom_trigger_choice_kind(self, source: CardInstance, effect: EffectSpec, ctx: Context) -> str | None:
        if (
            self._catherine_reward_will_resolve(source, effect, ctx)
            and effect.timing is EffectTiming.ON_DAMAGE_FORCE
            and len(source.owner.base) >= BASE_CAP
        ):
            return "ally_base"
        return None

    def _catherine_reward_will_resolve(self, source: CardInstance, effect: EffectSpec, ctx: Context) -> bool:
        damage_source = ctx.source
        target = ctx.target
        return (
            source.card.id == "purple_03_02_01_01"
            and not getattr(ctx, "_catherine_rewarded", False)
            and source.area is AreaType.FIELD
            and source.owner is self.engine.state.active
            and isinstance(damage_source, CardInstance)
            and damage_source is not source
            and damage_source.owner is source.owner
            and damage_source.area is AreaType.FIELD
            and damage_source.card.type in (CardType.F_MINION, CardType.B_MINION)
            and self._card_is_color(damage_source.card, Color.PURPLE)
            and isinstance(target, ForceInstance)
            and target.destroyed
            and getattr(ctx, "damage_kind", None) == "minion_dp"
        )

    def _card_is_color(self, card: Any, color: Color) -> bool:
        if getattr(card, "mana_color", None) is color:
            return True
        return color in getattr(card, "cost", {})

    def _custom_source_effect_sequence(self, source: CardInstance, effect: EffectSpec, ctx: Context) -> list[str]:
        if source.card.id == "purple_07_02_01_00" and effect.timing is EffectTiming.ON_DESTROY:
            return [
                kind for kind in ("enemy_minion", "enemy_force")
                if self._eligible_targets(source.owner, kind, None, effect, source_ci=source)
            ]
        if source.card.id == "red_06_02_02_01" and effect.timing is EffectTiming.ON_SUMMON:
            if not self._eligible_targets(
                source.owner,
                "ally_colorless_mana_token",
                None,
                effect,
                source_ci=source,
            ):
                return []
            sequence = ["ally_colorless_mana_token"]
            if self._eligible_targets(source.owner, "enemy_minion", None, effect, source_ci=source):
                sequence.append("enemy_minion")
            return sequence
        if source.card.id == "red_08_03_02_00" and effect.timing is EffectTiming.ON_CAST_MAGIC:
            if not self._eligible_targets(
                source.owner,
                "ally_colorless_mana_token",
                None,
                effect,
                source_ci=source,
            ):
                return []
            sequence = ["ally_colorless_mana_token"]
            if self._eligible_targets(
                source.owner,
                "pc02_fossil_dragon",
                None,
                effect,
                source_ci=source,
            ) or self._revealed_cards_for_effect(source.owner, "pc02_fossil_dragon"):
                sequence.append("pc02_fossil_dragon")
            return sequence
        return []

    def _defer_source_effect_choice(self, source: CardInstance, effect: Any, ctx: Context) -> bool | None:
        if self.prompt is not None:
            return None
        if not isinstance(effect, EffectSpec):
            return False
        prompted = self._prompted_source_effect_resolution
        if prompted is not None and prompted[0] is source and prompted[1] is effect:
            self._prompted_source_effect_resolution = None
            return False
        player = source.owner
        chooser = self._other_player(player) if effect.params.get("target_chooser") == "opponent" else player
        if not self._is_user_controlled(chooser):
            return False
        self.engine._announce_effect_event(source, effect, ctx)
        if not effect.optional and effect.pre_target_fn is not None:
            before_pre_target = self._visual_state_snapshot()
            self.engine._run_pre_target_effect(effect, source, ctx)
            self._record_visual_changes(before_pre_target)
        sequence = self._custom_source_effect_sequence(source, effect, ctx)
        if sequence:
            self._pending_effect = {
                "mode": "source_deferred",
                "stage": "source_sequence",
                "target_sequence": sequence,
                "target_sequence_index": 0,
                "first_targets": [],
                "player": player,
                "source": source,
                "effect": effect,
                "context": ctx,
            }
            self._prompt_effect_target(player, sequence[0], None, 1, effect=effect, source_ci=source)
            return True
        if effect.optional and not self._effect_needs_target_choice(effect):
            self._pending_effect = {
                "mode": "source_deferred",
                "player": player,
                "source": source,
                "effect": effect,
                "context": ctx,
            }
            self._prompt_optional_effect(player, source, effect)
            return True
        if not self._effect_needs_target_choice(effect):
            if effect.params.get("choose_mana_color"):
                self._pending_effect = {
                    "mode": "source_deferred", "stage": "mana_color_choice",
                    "first_targets": [], "player": player, "source": source,
                    "effect": effect, "context": ctx,
                }
                self._prompt_mana_color_choice(player, source, effect)
                return True
            replacement_count = self._field_replacements_needed_for_effect(player, {"effect": effect}, [])
            replacement_player = self._field_replacement_player(
                player,
                {"effect": effect, "source": source},
            )
            if replacement_count and self._is_user_controlled(replacement_player):
                self._pending_effect = {
                    "mode": "source_deferred",
                    "stage": "field_replacement",
                    "player": player,
                    "source": source,
                    "effect": effect,
                    "context": ctx,
                    "first_targets": [],
                    "field_replacement_targets": [],
                }
                self._prompt_effect_target(
                    replacement_player,
                    "ally_minion",
                    None,
                    replacement_count,
                    effect=effect,
                    source_ci=source,
                )
                return True
            generated_base_count = self._generated_base_replacement_count(player, effect)
            if generated_base_count > 0:
                self._pending_effect = {
                    "mode": "source_deferred",
                    "stage": "base_replacement",
                    "player": player,
                    "source": source,
                    "effect": effect,
                    "context": ctx,
                    "first_targets": [],
                    "base_replacement_targets": [],
                }
                self._prompt_effect_target(player, "ally_base", None, generated_base_count, effect=effect, source_ci=source)
                return True
            return False
        kind = self._resolve_effect_target_kind(
            source,
            effect,
            ctx,
        )
        eligible = self._eligible_targets(chooser, kind, None, effect, source_ci=source) if kind else []
        look_window = self._revealed_cards_for_effect(player, kind) if kind else []
        if kind is None or (not eligible and not look_window):
            if self._defer_generated_base_replacement("source_deferred", player, source, effect, ctx):
                return True
            if kind is None:
                return False
            followup_kind = effect.params.get("followup_target_kind")
            if followup_kind and not effect.optional:
                followup_count = self._followup_target_count(player, effect)
                followup_eligible = self._eligible_targets(
                    player, str(followup_kind), None, None, source_ci=source
                )
                if followup_eligible and followup_count > 0:
                    self._pending_effect = {
                        "mode": "source_deferred",
                        "stage": "followup_target",
                        "first_targets": [],
                        "player": player,
                        "source": source,
                        "effect": effect,
                        "context": ctx,
                    }
                    self._prompt_effect_target(
                        player,
                        str(followup_kind),
                        None,
                        min(followup_count, len(followup_eligible)),
                        source_ci=source,
                    )
                    return True
            return False
        target_count = min(
            self._target_count_for_effect(player, effect, source_ci=source),
            len(eligible),
        ) if eligible else 1
        if target_count <= 0:
            return False
        self._pending_effect = {
            "mode": "source_deferred",
            "player": player,
            "source": source,
            "effect": effect,
            "context": ctx,
            "target_chooser": chooser,
        }
        self._prompt_effect_target(chooser, kind, None, target_count, effect=effect, source_ci=source)
        return True

    def _resolve_pre_prompted_trigger(self, pending: dict[str, Any]) -> None:
        source = self._pending_effect_source(pending)
        effect = pending.get("effect")
        if not isinstance(source, CardInstance) or not isinstance(effect, EffectSpec):
            self.engine.triggers.resolve_all()
            return
        marker = (source, effect)
        self._prompted_trigger_resolution = marker
        try:
            self.engine.triggers.resolve_all()
        finally:
            if self._prompted_trigger_resolution is marker:
                self._prompted_trigger_resolution = None

    def _finish_pending_effect(self, target: Any) -> None:
        pending = self._pending_effect
        self._pending_effect = None
        player = pending["player"]
        if isinstance(target, list):
            queued_targets = [item for item in target if item is not None]
        else:
            queued_targets = [] if target is None else [target]
        if pending.get("mode") == "force_base":
            replacement = queued_targets[0] if queued_targets else None
            if not isinstance(replacement, CardInstance):
                raise IllegalActionError("choose a base card to replace")
            self._apply_force_base_choice(pending["force"], pending["card"], replacement.iid)
            return
        if pending.get("stage") == "mana_color_choice":
            color_target = queued_targets[0] if queued_targets else None
            if not isinstance(color_target, Color):
                raise IllegalActionError("choose a mana color")
            source = self._pending_effect_source(pending)
            if source is None:
                raise IllegalActionError("effect source missing")
            source.flags = {
                flag for flag in source.flags
                if not flag.startswith("pending_mana_color:")
            }
            source.flags.add(f"pending_mana_color:{color_target.name}")
            queued_targets = list(pending.get("first_targets") or [])
            pending = {
                **pending,
                "stage": "mana_color_choice_done",
            }
        if pending.get("stage") == "source_sequence":
            sequence_targets = list(pending.get("first_targets") or []) + queued_targets
            sequence = list(pending.get("target_sequence") or [])
            next_index = int(pending.get("target_sequence_index", 0)) + 1
            source = self._pending_effect_source(pending)
            while next_index < len(sequence):
                kind = sequence[next_index]
                if source is not None and (
                    self._eligible_targets(player, kind, None, pending.get("effect"), source_ci=source)
                    or self._revealed_cards_for_effect(player, kind)
                ):
                    self._pending_effect = {
                        **pending,
                        "target_sequence_index": next_index,
                        "first_targets": sequence_targets,
                    }
                    self._prompt_effect_target(player, kind, None, 1, effect=pending.get("effect"), source_ci=source)
                    return
                next_index += 1
            pending = {
                **pending,
                "stage": "source_sequence_done",
                "first_targets": sequence_targets,
            }
            queued_targets = sequence_targets
        if pending.get("stage") == "base_replacement":
            replacement_targets = list(pending.get("base_replacement_targets") or []) + queued_targets
            groups = list(pending.get("base_replacement_groups") or [])
            next_index = int(pending.get("base_replacement_index", 0)) + 1
            source = self._pending_effect_source(pending)
            while next_index < len(groups):
                owner, count = groups[next_index]
                if self._is_user_controlled(owner):
                    break
                replacement_targets.extend(
                    self._auto_effect_targets(
                        owner,
                        "ally_base",
                        count,
                        count,
                    )
                )
                next_index += 1
            if next_index < len(groups):
                owner, count = groups[next_index]
                self._pending_effect = {
                    **pending,
                    "base_replacement_index": next_index,
                    "base_replacement_targets": replacement_targets,
                }
                self._prompt_effect_target(owner, "ally_base", None, count, source_ci=source)
                return
            pending = {
                **pending,
                "base_replacement_targets": replacement_targets,
            }
            queued_targets = list(pending.get("first_targets") or [])
        elif pending.get("stage") == "field_replacement":
            pending = {
                **pending,
                "field_replacement_targets": list(pending.get("field_replacement_targets") or []) + queued_targets,
            }
            queued_targets = list(pending.get("first_targets") or [])
        elif self._mandatory_followup_target_kind(pending) and pending.get("stage") != "followup_target":
            source = self._pending_effect_source(pending)
            kind = self._mandatory_followup_target_kind(pending)
            effect = pending.get("effect")
            if source is not None and kind and isinstance(effect, EffectSpec):
                chooser = self._other_player(player) if effect.params.get("followup_target_chooser") == "opponent" else player
                excluded = self._followup_excluded_targets({**pending, "first_targets": queued_targets})
                raw_eligible = [
                    target
                    for target in self._eligible_targets(chooser, kind, pending.get("action"), None, source_ci=source)
                    if target not in excluded
                ]
                eligible = self._exclude_followup_protected_targets(raw_eligible, effect, source)
                followup_count = self._followup_target_count(player, effect)
                if (eligible and followup_count > 0 and self._is_user_controlled(chooser)
                        and (queued_targets or not effect.optional)):
                    self._pending_effect = {
                        **pending,
                        "stage": "followup_target",
                        "first_targets": queued_targets,
                        "followup_chooser": chooser,
                    }
                    protected = [target for target in raw_eligible if target not in eligible]
                    self._prompt_effect_target(
                        chooser,
                        kind,
                        pending.get("action"),
                        min(followup_count, len(eligible)),
                        excluded_targets=[*excluded, *protected],
                        source_ci=source,
                    )
                    return
        elif self._optional_followup_target_kind(pending) and pending.get("stage") != "followup_target":
            source = self._pending_effect_source(pending)
            if source is not None:
                self._pending_effect = {
                    **pending,
                    "stage": "followup_optional",
                    "first_targets": queued_targets,
                }
                self._prompt_optional_effect(player, source, pending["effect"])
                return
        if pending.get("stage") == "followup_target":
            queued_targets = list(pending.get("first_targets") or []) + queued_targets
        if self._effect_needs_mana_color_choice(pending) and pending.get("stage") != "mana_color_choice_done":
            source = self._pending_effect_source(pending)
            self._pending_effect = {
                **pending,
                "stage": "mana_color_choice",
                "first_targets": queued_targets,
            }
            self._prompt_mana_color_choice(player, source, pending.get("effect"))
            return
        if pending.get("stage") not in {"base_replacement", "field_replacement"}:
            field_replacements_needed = self._field_replacements_needed_for_effect(player, pending, queued_targets)
            replacement_player = self._field_replacement_player(player, pending)
            if field_replacements_needed and self._is_user_controlled(replacement_player):
                source = self._pending_effect_source(pending)
                self._pending_effect = {
                    **pending,
                    "stage": "field_replacement",
                    "first_targets": queued_targets,
                    "field_replacement_targets": [],
                }
                self._prompt_effect_target(
                    replacement_player,
                    "ally_minion",
                    None,
                    field_replacements_needed,
                    source_ci=source,
                )
                return
            replacement_groups = self._base_replacement_groups_for_effect(player, pending, queued_targets)
            if replacement_groups:
                source = self._pending_effect_source(pending)
                replacement_targets: list[Any] = []
                replacement_index = 0
                while replacement_index < len(replacement_groups):
                    owner, count = replacement_groups[replacement_index]
                    if self._is_user_controlled(owner):
                        break
                    replacement_targets.extend(
                        self._auto_effect_targets(
                            owner,
                            "ally_base",
                            count,
                            count,
                        )
                    )
                    replacement_index += 1
                if replacement_index >= len(replacement_groups):
                    pending = {
                        **pending,
                        "stage": "base_replacement",
                        "first_targets": queued_targets,
                        "base_replacement_groups": replacement_groups,
                        "base_replacement_index": replacement_index,
                        "base_replacement_targets": replacement_targets,
                    }
                    queued_targets = list(pending.get("first_targets") or [])
                else:
                    owner, count = replacement_groups[replacement_index]
                    self._pending_effect = {
                        **pending,
                        "stage": "base_replacement",
                        "first_targets": queued_targets,
                        "base_replacement_groups": replacement_groups,
                        "base_replacement_index": replacement_index,
                        "base_replacement_targets": replacement_targets,
                    }
                    self._prompt_effect_target(owner, "ally_base", None, count, source_ci=source)
                    return
        self._resolve_pending_effect_with_targets(pending, queued_targets)

    def _defer_generated_base_replacement(
            self,
            mode: str,
            player: Player,
            source: CardInstance,
            effect: EffectSpec,
            context: Context,
    ) -> bool:
        generated_base_count = self._generated_base_replacement_count(player, effect)
        if generated_base_count <= 0 or not self._is_user_controlled(player):
            return False
        self._pending_effect = {
            "mode": mode,
            "stage": "base_replacement",
            "player": player,
            "source": source,
            "effect": effect,
            "context": context,
            "first_targets": [],
            "base_replacement_targets": [],
        }
        self._prompt_effect_target(
            player,
            "ally_base",
            None,
            generated_base_count,
            effect=effect,
            source_ci=source,
        )
        return True

    def _generated_base_replacement_count(self, player: Player, effect: EffectSpec) -> int:
        outside_id = effect.params.get("place_outside_base_if_missing")
        if len(player.base) >= BASE_CAP and (
            effect.template_id == "place_colorless_mana"
            or bool(outside_id and not any(ci.card.id == outside_id for ci in player.base))
        ):
            return 1
        outside_count = effect.params.get("place_outside_base_amount")
        if outside_count is not None:
            min_white = effect.params.get("place_outside_base_min_white_mana")
            if min_white is not None:
                white_count = sum(1 for mana in player.base if self.engine._mana_color_of(mana) is Color.WHITE)
                if white_count < int(min_white):
                    return 0
            count = int(outside_count)
            if count <= 0:
                return 0
            return min(count, max(0, len(player.base) + count - BASE_CAP))
        return 0

    def _needs_generated_base_replacement(self, player: Player, effect: EffectSpec) -> bool:
        return self._generated_base_replacement_count(player, effect) > 0

    def _field_replacements_needed_for_effect(
            self,
            player: Player,
            pending: dict[str, Any],
            targets_to_field: list[Any],
    ) -> int:
        effect = pending.get("effect")
        if not isinstance(effect, EffectSpec):
            return 0
        amount = 0
        replacement_player = player
        entry_area = effect.params.get("field_entry_source_area")
        if entry_area is not None:
            try:
                entry_area = AreaType(entry_area)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"invalid field_entry_source_area on effect: {entry_area!r}") from exc
        selected_field_entries = sum(
            1 for target in targets_to_field
            if isinstance(target, CardInstance) and (entry_area is None or target.area is entry_area)
        )
        if effect.template_id in {"create_tokens", "create_field_minions"}:
            replacement_player = self._token_recipient_for_effect(
                player,
                effect,
                self._pending_effect_source(pending),
            )
            selected_amount = pending.get("token_count")
            amount = self._token_amount_for_effect(player, effect) if selected_amount is None else selected_amount
        elif effect.template_id == "summon_from_trash":
            field_entry_count = effect.params.get("field_entry_count")
            if field_entry_count is None:
                amount = selected_field_entries
            elif isinstance(field_entry_count, bool) or not isinstance(field_entry_count, int) or field_entry_count < 0:
                raise ValueError(f"invalid field_entry_count on effect: {field_entry_count!r}")
            else:
                amount = field_entry_count
        elif effect.params.get("source_enters_field"):
            amount = 1
        elif effect.params.get("creates_one_field_minion") and targets_to_field:
            amount = 1
        elif effect.params.get("field_entries_from_destroyed_group") and targets_to_field:
            context = pending.get("context")
            amount = sum(
                1 for target in getattr(context, "destroyed_group", ()) or ()
                if isinstance(target, CardInstance) and target.owner is player
                and target in player.trash and target.card.type is CardType.F_MINION
                and effect.params["field_entries_from_destroyed_group"] in target.card.race_jp.split("|")
            )
        elif effect.target_kind == "ally_minion_base":
            amount = selected_field_entries
        elif effect.params.get("puts_targets_on_field"):
            amount = selected_field_entries
        if not amount:
            amount = sum(
                1 for target in targets_to_field
                if isinstance(target, CardInstance) and target.area is AreaType.TRASH
                and (target.card.id == "purple_04_02_01_00" or any(
                    effect.params.get("return_from_trash_enters_field") for effect in target.card.effects))
            )
        if amount <= 0:
            return 0
        return max(0, len(replacement_player.field) + amount - FIELD_CAP)

    def _token_recipient_for_effect(
            self,
            player: Player,
            effect: EffectSpec,
            source_ci: CardInstance | None,
    ) -> Player:
        controller = source_ci.owner if source_ci is not None else player
        recipient = effect.params.get("token_recipient", "owner")
        if recipient == "owner":
            return controller
        if recipient == "opponent":
            return self._other_player(controller)
        raise IllegalActionError(f"unsupported token recipient {recipient!r}")

    def _field_replacement_player(self, player: Player, pending: dict[str, Any]) -> Player:
        effect = pending.get("effect")
        if isinstance(effect, EffectSpec) and effect.template_id in {"create_tokens", "create_field_minions"}:
            return self._token_recipient_for_effect(
                player,
                effect,
                self._pending_effect_source(pending),
            )
        return player

    def _base_replacement_groups_for_effect(
            self,
            player: Player,
            pending: dict[str, Any],
            targets_to_base: list[Any],
    ) -> list[tuple[Player, int]]:
        effect = pending.get("effect")
        if not isinstance(effect, EffectSpec):
            return []
        generated = self._generated_base_replacement_count(player, effect)
        if not targets_to_base and generated <= 0:
            return []
        target_counts: list[tuple[Player, int]] = []
        if (
            effect.template_id in {"place_base_from_hand", "place_base_from_deck"}
            or effect.params.get("puts_targets_on_base")
        ):
            target_counts.append((player, len(targets_to_base)))
        elif effect.template_id == "move_to_base_targets" or effect.params.get("moves_targets_to_base"):
            move_targets = list(targets_to_base)
            if effect.params.get("followup_target_kind"):
                first_targets = list(pending.get("first_targets") or [])
                move_targets = [target for target in targets_to_base if target not in first_targets]
            target_counts = self.engine.base_move_entry_counts(
                target for target in move_targets if isinstance(target, CardInstance)
            )
        outside_amount = effect.params.get("place_outside_base_amount")
        if (
            isinstance(outside_amount, int)
            and not isinstance(outside_amount, bool)
            and outside_amount > 0
            and generated > 0
        ):
            for index, (existing_owner, count) in enumerate(target_counts):
                if existing_owner is player:
                    target_counts[index] = (existing_owner, count + outside_amount)
                    break
            else:
                target_counts.append((player, outside_amount))
        groups: list[tuple[Player, int]] = []
        for owner, count in target_counts:
            overflow = max(0, len(owner.base) + count - BASE_CAP)
            replacements_needed = min(count, overflow)
            if replacements_needed:
                groups.append((owner, replacements_needed))
        return groups

    def _queue_policy_targets(self, player: Player, targets: list[Any]) -> None:
        if not targets:
            return
        policy = self.engine.policy_for(player)
        if hasattr(policy, "queue_targets"):
            policy.queue_targets(targets)
        else:
            self.human_policy.queue_targets(targets)

    def _auto_effect_targets(
            self,
            player: Player,
            kind: str,
            min_n: int,
            max_n: int,
            *,
            effect: EffectSpec | None = None,
            source_ci: CardInstance | None = None,
            excluded_targets: list[Any] | None = None,
    ) -> list[Any]:
        eligible = self._eligible_targets(player, kind, None, effect, source_ci=source_ci)
        if excluded_targets:
            eligible = [target for target in eligible if target not in excluded_targets]
        if not eligible or max_n <= 0:
            return []
        policy = self.engine.policy_for(player)
        previous_context = getattr(self.engine, "_target_selection_context", None)
        self.engine._target_selection_context = {"source": source_ci, "effect": effect}
        try:
            selected = list(policy.choose_target(self.engine, kind, min_n, max_n, eligible))[:max_n]
            if len(selected) < min_n:
                for target in eligible:
                    if target in selected:
                        continue
                    selected.append(target)
                    if len(selected) >= min_n:
                        break
            return selected[:max_n]
        finally:
            if previous_context is None:
                try:
                    delattr(self.engine, "_target_selection_context")
                except AttributeError:
                    pass
            else:
                self.engine._target_selection_context = previous_context

    def _run_pending_effect_callback(self, pending: dict[str, Any]) -> None:
        source = pending["source"]
        effect = pending["effect"]
        ctx = pending["context"]
        marker = object()
        previous_count = getattr(ctx, "_create_tokens_count", marker)
        if "token_count" in pending:
            setattr(ctx, "_create_tokens_count", pending["token_count"])
        try:
            self.engine._record_effect_event(source, effect, ctx)
            self.engine._run_effect_callback(effect.fn, source, self.engine.state, ctx, effect=effect)
        finally:
            if previous_count is marker:
                try:
                    delattr(ctx, "_create_tokens_count")
                except AttributeError:
                    pass
            else:
                setattr(ctx, "_create_tokens_count", previous_count)

    def _resolve_pending_effect_with_targets(self, pending: dict[str, Any], queued_targets: list[Any]) -> None:
        player = pending["player"]
        base_replacement_targets = list(pending.get("base_replacement_targets") or [])
        field_replacement_targets = list(pending.get("field_replacement_targets") or [])
        before = self._visual_state_snapshot()
        effect = pending.get("effect")
        # Generated Core placement checks mana colors before making room.
        # Queue those replacements so place_cores_to_base consumes them after
        # the threshold check, instead of ejecting the counted mana first.
        queue_generated_base = (
            isinstance(effect, EffectSpec)
            and effect.params.get("place_outside_base_amount") is not None
        )
        for target in base_replacement_targets:
            if not isinstance(target, CardInstance) or target not in target.owner.base:
                raise IllegalActionError("chosen replacement is not in its owner's base")
        if len({target.iid for target in base_replacement_targets}) != len(base_replacement_targets):
            raise IllegalActionError("base replacements must be distinct")
        if not queue_generated_base:
            for target in base_replacement_targets:
                self.engine._eject_base_card(target.owner, target, reason="replacement")
        if pending.get("skip_discards_effect") and not queued_targets and not base_replacement_targets and not field_replacement_targets:
            self.engine.triggers.discard_pending(
                instance=pending.get("source"),
                trigger=pending.get("effect"),
            )
            source = pending.get("source")
            if isinstance(source, CardInstance):
                self.engine.complete_magic_source_effect(source, pending.get("effect"), pending.get("context"))
        policy_batches: list[tuple[Any, list[Any]]] = []

        def add_policy_targets(owner: Player, targets: list[Any]) -> None:
            if not targets:
                return
            policy = self.engine.policy_for(owner)
            if not hasattr(policy, "queue_targets"):
                policy = self.human_policy
            for existing_policy, existing_targets in policy_batches:
                if existing_policy is policy:
                    existing_targets.extend(targets)
                    return
            policy_batches.append((policy, list(targets)))

        if pending.get("stage") == "followup_target":
            first_count = len(pending.get("first_targets") or [])
            add_policy_targets(pending.get("target_chooser", player), queued_targets[:first_count])
            add_policy_targets(pending.get("followup_chooser", player), queued_targets[first_count:])
        else:
            add_policy_targets(pending.get("target_chooser", player), queued_targets)
        for owner in self.engine.state.players:
            owner_field_replacements = [
                target for target in field_replacement_targets
                if isinstance(target, CardInstance) and target.owner is owner
            ]
            add_policy_targets(owner, owner_field_replacements)
        if queue_generated_base:
            add_policy_targets(player, base_replacement_targets)
        for policy, targets in policy_batches:
            policy.queue_targets(targets)
        self._queue_magic_effect_target_animation(pending, queued_targets)
        if pending["mode"] == "main":
            source = self._pending_effect_source(pending)
            effect = pending.get("effect")
            marker = (source, effect) if isinstance(source, CardInstance) and isinstance(effect, EffectSpec) else None
            if marker is not None:
                self._prompted_source_effect_resolution = marker
                self._prompted_trigger_resolution = marker
            try:
                self.engine.apply(pending["action"])
            finally:
                if marker is not None and self._prompted_source_effect_resolution is marker:
                    self._prompted_source_effect_resolution = None
                if marker is not None and self._prompted_trigger_resolution is marker:
                    self._prompted_trigger_resolution = None
            self._record_visual_changes(before)
        elif pending["mode"] == "main_deferred":
            self._resolve_pre_prompted_trigger(pending)
            self._record_visual_changes(before)
        elif pending["mode"] == "trigger_deferred":
            self._run_pending_effect_callback(pending)
            self.engine.triggers.resolve_all()
            self._record_visual_changes(before)
        elif pending["mode"] == "source_deferred":
            self._run_pending_effect_callback(pending)
            self.engine.triggers.resolve_all()
            self._record_visual_changes(before)
        elif pending["mode"] == "attack_deferred":
            self._resolve_pre_prompted_trigger(pending)
            self._record_visual_changes(before)
            self._attack.priority = self._other_player(player)
            self._continue_attack_flow()
        elif pending["mode"] == "post_draw_discard":
            discard_count = int(pending.get("discard_count", 0))
            if len(queued_targets) != discard_count:
                raise IllegalActionError(
                    f"post-draw discard expected {discard_count} cards, received {len(queued_targets)}"
                )
            for target in queued_targets:
                if not isinstance(target, CardInstance):
                    raise IllegalActionError("post-draw discard target must be a CardInstance")
                self.engine.discard_from_hand(player, target)
            self.engine.complete_magic_source_effect(pending["source"], pending["effect"], pending["context"])
            self.engine.triggers.resolve_all()
            self._record_visual_changes(before)
        else:
            if pending["mode"] == "flash_deferred":
                self._resolve_pre_prompted_trigger(pending)
                self._record_visual_changes(before)
                if self._attack is not None:
                    self._attack.passes = 0
            else:
                source = self._pending_effect_source(pending)
                effect = pending.get("effect")
                marker = (source, effect) if isinstance(source, CardInstance) and isinstance(effect, EffectSpec) else None
                if marker is not None:
                    self._prompted_source_effect_resolution = marker
                try:
                    result = self.engine.apply_flash_action(player, pending["action"])
                finally:
                    if marker is not None and self._prompted_source_effect_resolution is marker:
                        self._prompted_source_effect_resolution = None
                self._record_visual_changes(before)
                if self._attack is not None:
                    if result == "pass":
                        self._attack.passes += 1
                    else:
                        self._attack.passes = 0
            if self._attack is not None:
                self._attack.priority = self._other_player(player)
                self._continue_attack_flow()
        log_targets = [
            self._effect_target_log_payload(target, owner=player)
            for target in queued_targets
            if target is not None
        ]
        event_payload = {
            "type": "effect_target",
            "actorName": player.name,
            "actorSide": player.side.name,
        }
        if log_targets:
            event_payload["targets"] = log_targets
        self._log_event(f"{player.name}: target selected", event_payload)
        self._log_public_reveals()

    def _queue_magic_effect_target_animation(self, pending: dict[str, Any], targets: list[Any]) -> None:
        source = self._pending_effect_source(pending)
        if not isinstance(source, CardInstance) or source.card.type is not CardType.MAGIC:
            return
        source_card = serialize_card(self.engine, source, self.asset_index)
        for target in targets:
            if target is None:
                continue
            meta = self._effect_target_log_payload(target, owner=source.owner)
            target_kind = meta.get("targetKind")
            if target_kind not in {"card", "force", "player"}:
                continue
            if target_kind == "card" and meta.get("area") not in {"field", "base"}:
                continue
            event = {
                "type": "effect_target",
                "side": source.owner.side.name,
                "sourceCard": source_card,
                "target": meta,
                "targetKind": target_kind,
                "targetSide": meta.get("ownerSide"),
                "targetLabel": meta.get("targetLabel") or meta.get("nameJp"),
            }
            if target_kind == "card":
                event["targetCardIid"] = meta.get("cardIid")
                event["targetArea"] = meta.get("area")
            elif target_kind == "force":
                event["targetForceId"] = meta.get("forceId")
            self._queue_animation_event(event)

    def _finish_optional_effect(self, use_effect: bool = False, *, token_count: int | None = None) -> None:
        pending = self._pending_effect
        self._pending_effect = None
        player = pending["player"]
        if token_count is not None:
            effect = pending.get("effect")
            if not isinstance(effect, EffectSpec) or effect.template_id != "create_tokens":
                raise IllegalActionError("token count is only valid for token creation effects")
            amount = int(effect.params.get("amount") or 0)
            if isinstance(token_count, bool) or not isinstance(token_count, int) or not 0 <= token_count <= amount:
                raise IllegalActionError("token count is outside the effect range")
            pending = {
                **pending,
                "token_count": token_count,
            }
            use_effect = token_count > 0
        if pending["mode"] in {"trigger_deferred", "source_deferred"}:
            before = self._visual_state_snapshot()
            if use_effect:
                replacements_needed = self._field_replacements_needed_for_effect(player, pending, [])
                replacement_player = self._field_replacement_player(player, pending)
                if replacements_needed and self._is_user_controlled(replacement_player):
                    source = self._pending_effect_source(pending)
                    self._pending_effect = {
                        **pending,
                        "stage": "field_replacement",
                        "first_targets": [],
                        "field_replacement_targets": [],
                    }
                    self._prompt_effect_target(
                        replacement_player,
                        "ally_minion",
                        None,
                        replacements_needed,
                        effect=None,
                        source_ci=source,
                    )
                    self._log_event(f"{player.name}: used optional effect", {
                        "type": "optional_effect",
                        "actorName": player.name,
                        "actorSide": player.side.name,
                        "used": True,
                    })
                    self._log_public_reveals()
                    return
                self._resolve_pending_effect_with_targets(pending, [])
            else:
                self.engine._cancel_effect_announcement(pending["source"], pending["effect"], pending["context"])
                self.engine.complete_magic_source_effect(pending["source"], pending["effect"], pending["context"])
                self.engine.triggers.resolve_all()
                self._record_visual_changes(before)
            self._log_event(f"{player.name}: {'used' if use_effect else 'skipped'} optional effect", {
                "type": "optional_effect",
                "actorName": player.name,
                "actorSide": player.side.name,
                "used": use_effect,
            })
            self._log_public_reveals()
            return
        if pending.get("stage") == "followup_optional":
            first_targets = list(pending.get("first_targets") or [])
            kind = self._optional_followup_target_kind(pending)
            if use_effect and kind:
                effect = pending["effect"]
                max_targets = int(effect.params.get("optional_followup_max_targets", 1))
                excluded = self._optional_followup_excluded_targets(pending)
                source = self._pending_effect_source(pending)
                eligible = [
                    target
                    for target in self._eligible_targets(player, kind, pending.get("action"), None, source_ci=source)
                    if target not in excluded
                ]
                if eligible:
                    self._pending_effect = {
                        **pending,
                        "stage": "followup_target",
                        "first_targets": first_targets,
                    }
                    self._prompt_effect_target(
                        player,
                        kind,
                        pending.get("action"),
                        max_targets,
                        excluded_targets=excluded,
                        source_ci=source,
                    )
                    return
            self._resolve_pending_effect_with_targets(pending, first_targets)
            return
        if not use_effect:
            self.engine.triggers.discard_pending(
                instance=pending.get("source"),
                trigger=pending.get("effect"),
            )
            source = pending.get("source")
            if isinstance(source, CardInstance):
                self.engine.complete_magic_source_effect(source, pending.get("effect"), pending.get("context"))
        else:
            pending = {
                **pending,
                "skip_discards_effect": False,
            }
            if pending["mode"] in {"main_deferred", "flash_deferred"}:
                replacements_needed = self._field_replacements_needed_for_effect(player, pending, [])
                if replacements_needed:
                    source = self._pending_effect_source(pending)
                    self._pending_effect = {
                        **pending,
                        "stage": "field_replacement",
                        "first_targets": [],
                        "field_replacement_targets": [],
                    }
                    self._prompt_effect_target(
                        player,
                        "ally_minion",
                        None,
                        replacements_needed,
                        effect=None,
                        source_ci=source,
                    )
                    self._log_event(f"{player.name}: used optional effect", {
                        "type": "optional_effect",
                        "actorName": player.name,
                        "actorSide": player.side.name,
                        "used": True,
                    })
                    self._log_public_reveals()
                    return
        before = self._visual_state_snapshot()
        if pending["mode"] == "main_deferred":
            self._resolve_pre_prompted_trigger(pending)
            self._record_visual_changes(before)
        elif pending["mode"] == "flash_deferred":
            self._resolve_pre_prompted_trigger(pending)
            self._record_visual_changes(before)
            if self._attack is not None:
                self._attack.passes = 0
                self._attack.priority = self._other_player(player)
                self._continue_attack_flow()
        self._log_event(f"{player.name}: {'used' if use_effect else 'skipped'} optional effect", {
            "type": "optional_effect",
            "actorName": player.name,
            "actorSide": player.side.name,
            "used": use_effect,
        })
        self._log_public_reveals()

    def _begin_deferred_play_resolution_prompt(
            self,
            player: Player,
            action: Action,
            mode: str,
            effect: EffectSpec,
    ) -> None:
        label = self._action_label(action)
        event = self._action_log_event(player, action, label)
        if mode == "main":
            ci = self._play_action_card(player, action)
            replacement_player = self._token_recipient_for_effect(player, effect, ci)
            replacements_needed = self._token_replacements_needed_before_play(
                player,
                ci.card,
                effect,
                action,
                ci,
            )
            if (
                ci.card.type is CardType.MAGIC
                and effect.template_id in {"create_tokens", "create_field_minions"}
                and replacements_needed
                and self._is_user_controlled(replacement_player)
            ):
                self._log_event(f"{player.name}: {label}", event)
                self._pending_effect = {
                    "mode": "main",
                    "stage": "field_replacement",
                    "action": action,
                    "player": player,
                    "source": ci,
                    "effect": effect,
                    "first_targets": [],
                    "field_replacement_targets": [],
                }
                self._prompt_effect_target(
                    replacement_player,
                    "ally_minion",
                    None,
                    replacements_needed,
                    effect=effect,
                    source_ci=ci,
                )
                return
        if mode == "main":
            ci = self._play_action_card(player, action)
            before = self._visual_state_snapshot()
            self.engine.play_card(
                ci,
                payment_base_iids=action.payload.get("payment_base_iids"),
                replace_field_iid=action.payload.get("replace_field_iid"),
                resolve_triggers=False,
            )
            pending_mode = "main_deferred"
        else:
            ci = self._play_action_card(player, action)
            self.engine.apply_flash_action(player, action, resolve_triggers=False)
            pending_mode = "flash_deferred"
        self._log_event(f"{player.name}: {label}", event)
        if self.prompt is not None:
            if mode == "flash" and self._attack is not None:
                self._attack.passes = 0
                self._attack.priority = self._other_player(player)
            self._log_public_reveals()
            return
        if mode == "main" and ci.card.type is CardType.F_MINION:
            # Resolve the actual summon queue after the Minion enters. The
            # trigger path announces the clause before asking for Token space.
            self.engine.triggers.resolve_all()
            self._record_visual_changes(before)
            self._log_public_reveals()
            return
        if not self.engine.triggers.has_pending(instance=ci, trigger=effect):
            self._resolve_deferred_play_without_effect(player, mode)
            return
        replacement_player = self._token_recipient_for_effect(player, effect, ci)
        replacements_needed = self._token_replacements_needed_after_play(player, effect, ci)
        self._pending_effect = {
            "mode": pending_mode,
            "player": player,
            "source": ci,
            "effect": effect,
            "skip_discards_effect": effect.optional,
        }
        if effect.optional:
            self._prompt_optional_effect(player, ci, effect)
            return
        if replacements_needed and self._is_user_controlled(replacement_player):
            self._pending_effect = {
                **self._pending_effect,
                "stage": "field_replacement",
                "first_targets": [],
                "field_replacement_targets": [],
            }
            self._prompt_effect_target(
                replacement_player,
                "ally_minion",
                None,
                replacements_needed,
                effect=effect,
                source_ci=ci,
            )
            return
        self.engine.triggers.resolve_all()
        self._log_public_reveals()

    def _post_draw_discard_effect_for_action(self, action: Action, player: Player) -> EffectSpec | None:
        if action.kind != "play_card":
            return None
        try:
            source = self._play_action_card(player, action)
        except IllegalActionError:
            return None
        card = source.card
        if card.type is not CardType.MAGIC:
            return None
        return next(
            (
                effect for effect in card.effects
                if effect.timing is EffectTiming.ON_CAST_MAGIC
                and effect.params.get("post_draw_discard_hand")
            ),
            None,
        )

    def _begin_post_draw_discard_effect(self, player: Player, action: Action, effect: EffectSpec) -> None:
        label = self._action_label(action)
        event = self._action_log_event(player, action, label)
        ci = self._play_action_card(player, action)
        before = self._visual_state_snapshot()
        self.engine.play_card(
            ci,
            payment_base_iids=action.payload.get("payment_base_iids"),
            resolve_triggers=False,
            resolve_source_effects=False,
        )
        ctx = Context(controller=player, source=ci)
        self.engine.prepare_manual_magic_effect(ci, effect, ctx)
        self.engine._record_effect_event(ci, effect, ctx)
        self.engine.draw(player, int(effect.params.get("draw_amount", 2)))
        self._record_visual_changes(before)
        self._log_event(f"{player.name}: {label}", event)
        discard_count = 0
        if effect.params.get("discard_count_from_destroyed_forces"):
            discard_count = min(
                self.engine.destroyed_forces_count(player),
                effect.max_targets,
                len(player.hand),
            )
        else:
            discard_count = min(effect.max_targets, len(player.hand))
        if discard_count:
            self._pending_effect = {
                "mode": "post_draw_discard",
                "player": player,
                "source": ci,
                "effect": effect,
                "context": ctx,
                "discard_count": discard_count,
            }
            self._prompt_effect_target(
                player,
                "hand_card",
                None,
                discard_count,
                effect=effect,
                source_ci=ci,
            )
            return
        before = self._visual_state_snapshot()
        self.engine.complete_magic_source_effect(ci, effect, ctx)
        self.engine.triggers.resolve_all()
        self._record_visual_changes(before)
        self._log_public_reveals()

    def _begin_pre_target_effect(self, player: Player, action: Action, effect: EffectSpec) -> None:
        label = self._action_label(action)
        event = self._action_log_event(player, action, label)
        source = self._play_action_card(player, action)
        before = self._visual_state_snapshot()
        self.engine.play_card(
            source,
            payment_base_iids=action.payload.get("payment_base_iids"),
            replace_field_iid=action.payload.get("replace_field_iid"),
            resolve_triggers=False,
            resolve_source_effects=False,
        )
        ctx = Context(controller=player, source=source)
        self.engine.prepare_manual_magic_effect(source, effect, ctx)
        self.engine._announce_effect_event(source, effect, ctx)
        self.engine._run_pre_target_effect(effect, source, ctx)
        self._record_visual_changes(before)
        self._log_event(f"{player.name}: {label}", event)

        kind = self._resolve_effect_target_kind(source, effect, ctx)
        eligible = (
            self._eligible_targets(player, kind, None, effect, source_ci=source)
            if kind is not None
            else []
        )
        if eligible:
            target_count = min(
                self._target_count_for_effect(player, effect, source_ci=source),
                len(eligible),
            )
            self._pending_effect = {
                "mode": "source_deferred",
                "player": player,
                "source": source,
                "effect": effect,
                "context": ctx,
            }
            self._prompt_effect_target(
                player,
                kind,
                None,
                target_count,
                effect=effect,
                source_ci=source,
            )
            return

        before = self._visual_state_snapshot()
        self.engine._record_effect_event(source, effect, ctx)
        self.engine._run_effect_callback(effect.fn, source, self.engine.state, ctx, effect=effect)
        self.engine.triggers.resolve_all()
        self._record_visual_changes(before)
        self._log_public_reveals()

    def _prompt_optional_effect(self, player: Player, source: CardInstance, effect: EffectSpec) -> None:
        if effect.template_id == "create_tokens":
            amount = int(effect.params.get("amount") or 0)
            options = [
                (
                    f"count_{count}",
                    f"{count} token" if count == 1 else f"{count} tokens",
                    {"useEffect": count > 0, "tokenCount": count},
                    {"choice": "token_count", "kind": "token_count", "tokenCount": count},
                )
                for count in range(amount + 1)
            ]
            self._set_prompt("optional_effect", f"Choose tokens for {source.card.name_jp}", options)
            self.prompt["choiceKind"] = "token_count"
            self.prompt["minimumTokenCount"] = 0
            self.prompt["maximumTokenCount"] = amount
        else:
            self._set_prompt("optional_effect", f"Use {source.card.name_jp} effect?", [
                ("yes", "Use effect", {"useEffect": True}, {"choice": "yes"}),
                ("no", "Skip", {"useEffect": False}, {"choice": "no"}),
            ])
        self.prompt["playerSide"] = player.side.name
        self.prompt["card"] = serialize_card(self.engine, source, self.asset_index)
        fields = self._effect_text_fields(source, effect, Context(controller=player, source=source))
        if fields:
            self.prompt.update(fields)

    def _begin_deferred_play_effect(self, player: Player, action: Action, mode: str) -> None:
        effect = self._targeted_effect_for_action(action, player)
        kind = self._target_kind_for_action(action, player)
        target_count = self._target_count_for_action(action, player)
        label = self._action_label(action)
        event = self._action_log_event(player, action, label)
        ci = self._play_action_card(player, action)
        if mode == "main":
            self.engine.play_card(
                ci,
                payment_base_iids=action.payload.get("payment_base_iids"),
                replace_field_iid=action.payload.get("replace_field_iid"),
                resolve_triggers=False,
            )
            pending_mode = "main_deferred"
        else:
            self.engine.apply_flash_action(player, action, resolve_triggers=False)
            pending_mode = "flash_deferred"
        self._log_event(f"{player.name}: {label}", event)
        if ci.card.type is CardType.F_MINION:
            # Resolve queued clauses in printed order. Pre-prompting the last
            # targeted clause bypasses earlier draw/buff/placement clauses.
            if mode == "flash" and self._attack is not None:
                self._attack.passes = 0
                self._attack.priority = self._other_player(player)
            self.engine.triggers.resolve_all()
            self._log_public_reveals()
            return
        if isinstance(effect, EffectSpec) and not self.engine.triggers.has_pending(
            instance=ci,
            trigger=effect,
        ):
            self._resolve_deferred_play_without_effect(player, mode)
            return
        sequence = self._custom_source_effect_sequence(
            ci,
            effect,
            Context(controller=player, source=ci),
        )
        if sequence:
            self._pending_effect = {
                "mode": pending_mode,
                "stage": "source_sequence",
                "target_sequence": sequence,
                "target_sequence_index": 0,
                "first_targets": [],
                "player": player,
                "action": action,
                "source": ci,
                "effect": effect,
            }
            self._prompt_effect_target(
                player,
                sequence[0],
                None,
                1,
                effect=effect,
                source_ci=ci,
            )
            return
        eligible_targets = self._eligible_targets(player, kind, None, effect, source_ci=ci) if kind else []
        if not eligible_targets:
            if kind and self._revealed_cards_for_effect(player, kind):
                self._pending_effect = {
                    "mode": pending_mode,
                    "player": player,
                    "action": action,
                    "source": ci,
                    "effect": effect,
                }
                self._prompt_effect_target(
                    player,
                    kind,
                    None,
                    1,
                    effect=effect,
                    source_ci=ci,
                )
                return
            followup_kind = effect.params.get("followup_target_kind") if isinstance(effect, EffectSpec) else None
            if followup_kind:
                followup_count = self._followup_target_count(player, effect)
                followup_eligible = self._eligible_targets(
                    player, str(followup_kind), None, None, source_ci=ci
                )
                if followup_eligible and followup_count > 0:
                    self._pending_effect = {
                        "mode": pending_mode,
                        "stage": "followup_target",
                        "first_targets": [],
                        "player": player,
                        "action": action,
                        "source": ci,
                        "effect": effect,
                    }
                    self._prompt_effect_target(
                        player,
                        str(followup_kind),
                        None,
                        min(followup_count, len(followup_eligible)),
                        source_ci=ci,
                    )
                    return
            self.engine.triggers.resolve_all()
            self._log_public_reveals()
            return
        if target_count <= 0:
            self.engine.triggers.resolve_all()
            self._log_public_reveals()
            return
        target_count = min(target_count, len(eligible_targets))
        self._pending_effect = {
            "mode": pending_mode,
            "player": player,
            "action": action,
            "source": ci,
            "effect": effect,
        }
        self._prompt_effect_target(player, kind, None, target_count, effect=effect, source_ci=ci)

    def _resolve_deferred_play_without_effect(self, player: Player, mode: str) -> None:
        self.engine.triggers.resolve_all()
        self._log_public_reveals()
        if mode == "flash" and self._attack is not None:
            self._attack.passes = 0
            self._attack.priority = self._other_player(player)
            self._continue_attack_flow()

    def _log_public_reveals(self) -> None:
        while self.engine.public_reveals:
            player, card, reason = self.engine.public_reveals.pop(0)
            self._log_event(f"{player.name}: revealed {card.card.name_jp} ({reason})", {
                "type": "reveal",
                "actorName": player.name,
                "actorSide": player.side.name,
                "card": self._card_log_payload(card),
                "reason": reason,
            })
            self._public_reveals.append({
                "playerName": player.name,
                "playerSide": player.side.name,
                "reason": reason,
                "card": serialize_card(self.engine, card, self.asset_index),
            })

    def _action_needs_effect_target(self, action: Action, player: Player) -> bool:
        kind = self._target_kind_for_action(action, player)
        effect = self._targeted_effect_for_action(action, player)
        source_ci = None
        try:
            source_ci = self._play_action_card(player, action)
        except IllegalActionError:
            source_ci = None
        if (source_ci is not None and source_ci.card.type is CardType.MAGIC
                and isinstance(effect, EffectSpec) and self._revealed_cards_for_effect(player, kind)):
            # The cast announces the effect before offering its private look window.
            return False
        chooser = self._other_player(player) if isinstance(effect, EffectSpec) and effect.params.get("target_chooser") == "opponent" else player
        if chooser is not player and not self._is_user_controlled(chooser):
            return False
        if kind is not None and bool(
            self._eligible_targets(chooser, kind, action, effect, source_ci=source_ci)
            or self._revealed_cards_for_effect(player, kind)
        ):
            if self._uses_exact_dynamic_targets(effect) and self._target_count_for_action(action, player) <= 0:
                return False
            return True
        followup_kind = effect.params.get("followup_target_kind") if isinstance(effect, EffectSpec) else None
        if not followup_kind:
            return False
        return bool(self._eligible_targets(player, str(followup_kind), action, None, source_ci=source_ci))

    def _play_effect_timing_for_card(self, card) -> EffectTiming | None:
        if card.type is CardType.F_MINION:
            return EffectTiming.ON_SUMMON
        if card.type is CardType.MAGIC:
            return EffectTiming.ON_CAST_MAGIC
        return None

    def _effect_needs_target_choice(self, effect: EffectSpec) -> bool:
        return bool(effect.target_kind or effect.target_kind_resolver) and not bool(effect.params.get("all_targets"))

    def _resolve_effect_target_kind(
            self,
            source: CardInstance,
            effect: EffectSpec,
            ctx: Context,
    ) -> str | None:
        return effect.resolve_target_kind(source, self.engine.state, ctx)

    def _targeted_effect_for_card(self, card, timing: EffectTiming | None) -> EffectSpec | None:
        if timing is None:
            return None
        return next(
            (
                effect for effect in card.effects
                if effect.timing is timing and self._effect_needs_target_choice(effect)
            ),
            None,
        )

    def _targeted_effect_for_action(self, action: Action, player: Player) -> EffectSpec | None:
        if action.kind != "play_card":
            return None
        try:
            source = self._play_action_card(player, action)
        except IllegalActionError:
            return None
        timing = self._play_effect_timing_for_card(source.card)
        if timing is None:
            return None
        context = Context(controller=player, source=source)
        return next(
            (
                effect for effect in source.card.effects
                if effect.timing is timing
                and self._effect_needs_target_choice(effect)
                and (effect.condition is None or effect.condition(source, self.engine.state, context))
            ),
            None,
        )

    def _token_amount_for_effect(self, player: Player, effect: EffectSpec) -> int:
        race = effect.params.get("amount_from_owner_base_race")
        if race:
            return self.engine.field_spawn_count_from_base_race(player, race)
        return int(effect.params.get("amount") or 0)

    def _token_replacements_needed_before_play(
            self,
            player: Player,
            card,
            effect: EffectSpec,
            action: Action | None = None,
            source_ci: CardInstance | None = None,
    ) -> int:
        if effect.template_id not in {"create_tokens", "create_field_minions"}:
            return 0
        recipient = self._token_recipient_for_effect(player, effect, source_ci)
        amount = self._token_amount_for_effect(player, effect)
        entering = 1 if recipient is player and card.type is CardType.F_MINION else 0
        explicit_field_replacement = bool(
            recipient is player
            and card.type is CardType.F_MINION
            and action is not None
            and action.payload.get("replace_field_iid") is not None
        )
        return max(
            0,
            len(recipient.field) + entering + amount - FIELD_CAP - int(explicit_field_replacement),
        )

    def _token_replacements_needed_after_play(
            self,
            player: Player,
            effect: EffectSpec,
            source_ci: CardInstance | None = None,
    ) -> int:
        if effect.template_id not in {"create_tokens", "create_field_minions"}:
            return 0
        amount = self._token_amount_for_effect(player, effect)
        recipient = self._token_recipient_for_effect(player, effect, source_ci)
        return max(0, len(recipient.field) + amount - FIELD_CAP)

    def _play_resolution_prompt_effect_for_action(self, action: Action, player: Player) -> EffectSpec | None:
        if action.kind != "play_card":
            return None
        try:
            source = self._play_action_card(player, action)
        except IllegalActionError:
            return None
        card = source.card
        if card.type not in (CardType.F_MINION, CardType.MAGIC):
            return None
        timing = self._play_effect_timing_for_card(card)
        if timing is None:
            return None
        for effect in card.effects:
            if effect.timing is not timing or self._effect_needs_target_choice(effect):
                continue
            if card.type is CardType.MAGIC and effect.template_id not in {"create_tokens", "create_field_minions"}:
                continue
            if effect.optional or self._token_replacements_needed_before_play(
                player,
                card,
                effect,
                action,
                source,
            ) > 0:
                return effect
        return None

    def _target_kind_for_action(self, action: Action, player: Player) -> str | None:
        if action.kind != "play_card":
            return None
        effect = self._targeted_effect_for_action(action, player)
        if effect is not None:
            source = self._play_action_card(player, action)
            return self._resolve_effect_target_kind(
                source,
                effect,
                Context(controller=player, source=source),
            )
        card = self._play_action_card(player, action).card
        return TARGETED_CARD_KINDS.get(card.id)

    def _target_count_for_action(self, action: Action, player: Player) -> int:
        if action.kind != "play_card":
            return 1
        effect = self._targeted_effect_for_action(action, player)
        if effect is not None:
            return self._target_count_for_effect(
                player,
                effect,
                source_ci=self._play_action_card(player, action),
                action=action,
            )
        card = self._play_action_card(player, action).card
        return TARGETED_CARD_COUNTS.get(card.id, 1)

    def _uses_exact_dynamic_targets(self, effect: EffectSpec | None) -> bool:
        return bool(effect and (
            effect.params.get("exact_target_count_from_own_green_minions")
            or effect.params.get("exact_target_count_from_own_blessed_minions")
            or effect.params.get("exact_target_count_from_own_min_dp") is not None
            or effect.params.get("exact_target_count_from_own_destroyed_forces")
            or effect.params.get("exact_target_count_from_opponent_destroyed_forces")
            or effect.params.get("discard_count_from_destroyed_forces")
        ))

    def _target_count_for_effect(
            self,
            player: Player,
            effect: EffectSpec | None,
            *,
            source_ci: CardInstance | None = None,
            action: Action | None = None,
    ) -> int:
        if effect is None:
            return 1
        if effect.params.get("exact_target_count_from_own_green_minions"):
            if source_ci is None:
                raise ValueError("dynamic Green Minion target count requires an effect source")
            own_green_count = sum(
                1
                for minion in source_ci.owner.field
                if self.engine._card_color(minion.card) is Color.GREEN
            )
            eligible = self._eligible_targets(
                player,
                effect.target_kind or "",
                action,
                effect,
                source_ci=source_ci,
            )
            return min(own_green_count, len(eligible))
        if effect.params.get("exact_target_count_from_own_blessed_minions"):
            if source_ci is None:
                raise ValueError("dynamic blessed Minion target count requires an effect source")
            own_blessed_count = sum(
                1
                for minion in source_ci.owner.field
                if any(
                    mana.area is AreaType.BLESSING and mana.owner is source_ci.owner
                    for mana in minion.blessings
                )
            )
            eligible = self._eligible_targets(
                player,
                effect.target_kind or "",
                action,
                effect,
                source_ci=source_ci,
            )
            return min(own_blessed_count, len(eligible))
        if effect.params.get("exact_target_count_from_own_min_dp") is not None:
            if source_ci is None:
                raise ValueError("dynamic min-DP target count requires an effect source")
            min_dp = int(effect.params["exact_target_count_from_own_min_dp"])
            replace_field_iid = (
                action.payload.get("replace_field_iid")
                if action is not None and action.kind == "play_card"
                else None
            )
            own_dp_count = sum(
                1
                for minion in source_ci.owner.field
                if minion.iid != replace_field_iid and self.engine.effective_dp(minion) >= min_dp
            )
            if (
                source_ci.card.type is CardType.F_MINION
                and source_ci.area is AreaType.HAND
                and source_ci not in source_ci.owner.field
                and self.engine.effective_dp(source_ci) >= min_dp
            ):
                own_dp_count += 1
            eligible = self._eligible_targets(
                player,
                effect.target_kind or "",
                action,
                effect,
                source_ci=source_ci,
            )
            return min(own_dp_count, len(eligible))
        if effect.params.get("exact_target_count_from_own_destroyed_forces"):
            return max(0, self.engine.destroyed_forces_count(player))
        if effect.params.get("exact_target_count_from_opponent_destroyed_forces"):
            destroyed = self.engine.destroyed_forces_count(self._other_player(player))
            eligible = self._eligible_targets(
                player,
                effect.target_kind or "",
                action,
                effect,
                source_ci=source_ci,
            )
            return min(destroyed, len(eligible))
        if effect.params.get("discard_count_from_destroyed_forces"):
            return min(
                self.engine.destroyed_forces_count(player),
                effect.max_targets,
                len(player.hand),
            )
        return max(1, effect.max_targets + self._extra_rest_targets(player, effect))

    def _extra_rest_targets(self, player: Player, effect: EffectSpec | None) -> int:
        if effect is None or effect.template_id != "rest_targets":
            return 0
        return 1 if any(
            ci.card.id == "green_04_02_01_01" and ci.area is AreaType.FIELD
            for ci in player.field
        ) else 0

    def _attack_target_kind_for_attacker(self, attacker: CardInstance) -> str | None:
        effect = self._targeted_effect_for_card(attacker.card, EffectTiming.ON_ATTACK)
        if effect is not None:
            return effect.target_kind
        return TARGETED_ATTACK_CARD_KINDS.get(attacker.card.id)

    def _play_action_card(self, player: Player, action: Action) -> CardInstance:
        return self.engine._find(player.hand, action.payload["iid"])

    def _prompt_effect_target(
            self,
            player: Player,
            kind: str,
            action: Action | None = None,
            target_count: int = 1,
            effect: EffectSpec | None = None,
            source_ci: CardInstance | None = None,
            excluded_targets: list[Any] | None = None,
    ) -> None:
        options = []
        capacity_choice = bool(self._pending_effect and self._pending_effect.get("stage") in {
            "base_replacement", "field_replacement", "blessing_return_replacement",
        })
        eligible_targets = self._eligible_targets(
            player, kind, None if capacity_choice else action,
            None if capacity_choice else effect,
            source_ci=None if capacity_choice else source_ci,
        )
        if excluded_targets:
            eligible_targets = [target for target in eligible_targets if target not in excluded_targets]
        deck_reorder = bool(
            effect
            and effect.params.get("deck_reorder") == "top_or_bottom"
        )
        if deck_reorder:
            if len(eligible_targets) != 1:
                raise IllegalActionError("deck top-or-bottom choice requires exactly one top card")
            top_card = eligible_targets[0]
            top_meta = self._effect_target_meta(top_card)
            top_meta.update({
                "kind": "deck_reorder_option",
                "choiceKind": "deck_top_or_bottom",
                "reorderPosition": "top",
            })
            options.extend([
                ("top", "deck_top", top_card, top_meta),
                (
                    "bottom",
                    "deck_bottom",
                    None,
                    {
                        "kind": "deck_reorder_option",
                        "choiceKind": "deck_top_or_bottom",
                        "reorderPosition": "bottom",
                        "targetKind": "deck_reorder",
                    },
                ),
            ])
        revealed = self._revealed_cards_for_effect(player, kind)
        no_target_look = bool(revealed) and not eligible_targets
        optional_choice = not capacity_choice and bool(
            (effect and (effect.optional or effect.min_targets == 0)) or no_target_look
        )
        exact_dynamic_targets = self._uses_exact_dynamic_targets(effect)
        variable_targets = bool(
            not capacity_choice and effect and (
                effect.params.get("allow_variable_targets")
                or effect.optional
                or effect.min_targets != effect.max_targets
            ) and not exact_dynamic_targets
        )
        min_target_count = (
            target_count
            if exact_dynamic_targets
            else 0 if optional_choice else max(0, effect.min_targets if effect else 1)
        )
        if eligible_targets:
            if exact_dynamic_targets:
                target_count = min(target_count, len(eligible_targets))
                min_target_count = target_count
            else:
                target_count = max(1, min(target_count, len(eligible_targets)))
        elif exact_dynamic_targets:
            target_count = 0
            min_target_count = 0
        if variable_targets:
            min_target_count = min(min_target_count, target_count)
        if not deck_reorder:
            for index, target in enumerate(eligible_targets):
                options.append((
                    f"e{index}",
                    self._effect_target_label(target),
                    target,
                    self._effect_target_meta(target),
                ))
        if optional_choice:
            options.append((
                "none",
                "No effect" if effect and effect.optional else "No reveal",
                None,
                {"kind": "effect_target_skip", "choiceKind": kind},
            ))
        message = f"Choose {kind.replace('_', ' ')}"
        if target_count > 1:
            message += f" ({target_count})"
        self._set_prompt("effect_target", message, options)
        self.prompt["choiceKind"] = "deck_top_or_bottom" if deck_reorder else kind
        self.prompt["playerSide"] = player.side.name
        self.prompt["requiredTargetCount"] = target_count
        self.prompt["minimumTargetCount"] = min_target_count if variable_targets else target_count
        self.prompt["maximumTargetCount"] = target_count
        self.prompt["allowVariableTargetCount"] = variable_targets
        self.prompt["allowTargetRejection"] = optional_choice
        if source_ci is not None:
            self.prompt["card"] = serialize_card(self.engine, source_ci, self.asset_index)
            if effect is not None:
                fields = self._effect_text_fields(source_ci, effect, Context(controller=player, source=source_ci))
                if fields:
                    self.prompt.update(fields)
        if revealed:
            self.prompt["revealedCards"] = [
                self._effect_target_meta(target) for target in revealed
            ]

    def _effect_target_label(self, target: CardInstance | ForceInstance | Force | Player) -> str:
        if isinstance(target, Card):
            return target.name_jp
        if isinstance(target, Player):
            return target.name
        if isinstance(target, ForceInstance):
            return target.force.name_jp
        if isinstance(target, Force):
            return target.name_jp
        return target.card.name_jp

    def _effect_target_position_label(self, target: CardInstance | ForceInstance | Force | Player) -> str:
        if isinstance(target, Player):
            return f"{target.side.name} PLAYER"
        if isinstance(target, ForceInstance):
            try:
                index = target.owner.forces.index(target) + 1
            except ValueError:
                index = None
            suffix = f" #{index}" if index is not None else ""
            return f"{target.owner.side.name} FORCE{suffix}"
        if isinstance(target, Force):
            return "FORCE CATALOG"
        zone_names = {
            AreaType.FIELD: ("FIELD", target.owner.field),
            AreaType.BASE: ("BASE", target.owner.base),
            AreaType.HAND: ("HAND", target.owner.hand),
            AreaType.DECK: ("DECK", target.owner.deck),
            AreaType.TRASH: ("TRASH", target.owner.trash),
            AreaType.REMOVED: ("REMOVED", target.owner.removed),
        }
        zone_name, zone = zone_names.get(target.area, (target.area.value.upper(), []))
        try:
            index = zone.index(target) + 1
        except ValueError:
            index = None
        suffix = f" #{index}" if index is not None else ""
        return f"{target.owner.side.name} {zone_name}{suffix}"

    def _effect_target_meta(self, target: CardInstance | ForceInstance | Force | Player) -> dict[str, Any]:
        if isinstance(target, Card):
            pending = self._pending_effect
            if not pending or not isinstance(pending.get("player"), Player):
                raise IllegalActionError("outside-card choice has no controller")
            preview = CardInstance(card=target, owner=pending["player"], iid=0, area=AreaType.OUTSIDE)
            payload = serialize_card(self.engine, preview, self.asset_index)
            payload.update({"kind": "effect_target", "targetKind": "card", "targetLabel": "OUTSIDE"})
            return payload
        if isinstance(target, Player):
            return {
                "kind": "effect_target",
                "targetKind": "player",
                "nameJp": target.name,
                "type": "player",
                "targetLabel": self._effect_target_position_label(target),
                "life": target.life,
                "maxLife": LIFE_CAP,
                "ownerSide": target.side.name,
            }
        if isinstance(target, ForceInstance):
            payload = serialize_force(self.engine, target, self.asset_index)
            payload.pop("id", None)
            payload.update({
                "kind": "effect_target",
                "targetKind": "force",
                "forceId": target.force.id,
                "type": "force",
                "targetLabel": self._effect_target_position_label(target),
            })
            return payload
        if isinstance(target, Force):
            return {
                "kind": "effect_target",
                "targetKind": "force_ability",
                "forceId": target.id,
                "nameJp": target.name_jp,
                "type": "force_ability",
                "targetLabel": "FORCE CATALOG",
                "assetUrl": self.asset_index.asset_url(target.id),
                "assetUrlEn": self.asset_index.asset_url_en(target.id),
            }
        payload = serialize_card(self.engine, target, self.asset_index)
        payload.update({
            "kind": "effect_target",
            "targetKind": "card",
            "cardIid": target.iid,
            "targetLabel": self._effect_target_position_label(target),
        })
        return payload

    def _effect_target_log_payload(self, target: Any, *, owner: Player | None = None) -> dict[str, Any]:
        if isinstance(target, Card):
            if owner is None:
                raise IllegalActionError("outside-card log has no controller")
            return {"kind": "effect_target", "targetKind": "card", "cardId": target.id,
                    "nameJp": target.name_jp, "type": target.type.value, "targetLabel": "OUTSIDE",
                    "ownerSide": owner.side.name, "area": AreaType.OUTSIDE.value}
        if isinstance(target, Color):
            return {
                "kind": "effect_target",
                "targetKind": "mana_color",
                "type": "mana_color",
                "manaColor": target.name,
                "nameJp": target.name,
                "targetLabel": target.name,
            }
        if isinstance(target, (Card, CardInstance, ForceInstance, Force, Player)):
            return self._effect_target_meta(target)
        return {
            "kind": "effect_target",
            "targetKind": "unknown",
            "type": "unknown",
            "label": str(target),
            "targetLabel": str(target),
        }

    def _revealed_cards_for_effect(self, player: Player, kind: str | None) -> list[CardInstance]:
        if not kind:
            return []
        count = LOOK_WINDOW_SIZES.get(kind)
        if count is None:
            if not kind.startswith("top"):
                return []
            match = re.match(r"top(\d+)_", kind)
            count = int(match.group(1)) if match else 4
        return list(player.deck[:count])

    def _entering_minion_for_action(self, player: Player, action: Action | None) -> CardInstance | None:
        if action is None or action.kind != "play_card":
            return None
        try:
            ci = self.engine._find(player.hand, action.payload["iid"])
        except IllegalActionError:
            return None
        if ci.card.type is CardType.F_MINION:
            return ci
        return None

    def _eligible_targets(
            self,
            player: Player,
            kind: str,
            action: Action | None = None,
            effect: EffectSpec | None = None,
            source_ci: CardInstance | None = None,
    ) -> list[Any]:
        opponent = self._other_player(player)
        if kind == "enemy_minion":
            return self._filter_card_targets_for_effect(player, list(opponent.field), action, effect, source_ci)
        if kind == "any_minion":
            return self._filter_card_targets_for_effect(player, list(player.field) + list(opponent.field), action, effect, source_ci)
        if kind == "enemy_minion_cost_at_most_4":
            return self._filter_card_targets_for_effect(player, [
                target for target in opponent.field
                if sum(target.card.cost.values()) <= 4
            ], action, effect, source_ci)
        if kind == "enemy_minion_cost_at_least_6":
            return self._filter_card_targets_for_effect(player, [
                target for target in opponent.field
                if sum(target.card.cost.values()) >= 6
            ], action, effect, source_ci)
        if kind == "enemy_minion_cost_at_most_3":
            return self._filter_card_targets_for_effect(player, [
                target for target in opponent.field
                if sum(target.card.cost.values()) <= 3
            ], action, effect, source_ci)
        if kind == "enemy_minion_or_force":
            selection_source, _ = self._effect_selection_source(player, action, source_ci)
            forces = self._filter_effect_targets(
                player,
                [force for force in opponent.forces if not force.destroyed],
                action,
                source_ci=source_ci,
                effect=effect,
            )
            return (
                self._filter_card_targets_for_effect(player, list(opponent.field), action, effect, source_ci)
                + self._filter_targets_for_effect(forces, effect, source_ci=selection_source)
            )
        if kind == "any_minion_or_force":
            selection_source, _ = self._effect_selection_source(player, action, source_ci)
            forces = self._filter_effect_targets(
                player,
                [
                    force
                    for owner in (player, opponent)
                    for force in owner.forces
                    if not force.destroyed
                ],
                action,
                source_ci=source_ci,
                effect=effect,
            )
            return (
                self._filter_card_targets_for_effect(player, list(player.field) + list(opponent.field), action, effect, source_ci)
                + self._filter_targets_for_effect(forces, effect, source_ci=selection_source)
            )
        if kind == "surprise_attack_targets":
            return self._filter_card_targets_for_effect(player, list(player.field) + list(opponent.field), action, effect, source_ci)
        if kind == "ally_minion":
            targets = list(player.field)
            entering = self._entering_minion_for_action(player, action)
            if entering is not None and entering not in targets:
                targets.append(entering)
            return self._filter_card_targets_for_effect(player, targets, action, effect, source_ci)
        if kind == "other_ally_minion":
            targets = [
                target for target in player.field
                if source_ci is None or target is not source_ci
            ]
            return self._filter_card_targets_for_effect(player, targets, action, effect, source_ci)
        if kind == "ally_minion_cost_at_most_4":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.field
                if sum(target.card.cost.values()) <= 4
            ], action, effect, source_ci)
        if kind in ("ally_base", "ally_mana"):
            return self._filter_card_targets_for_effect(player, list(player.base), action, effect, source_ci)
        if kind == "enemy_base":
            return self._filter_card_targets_for_effect(
                player, self.engine._eligible_targets(player, kind), action, effect, source_ci,
            )
        if kind == "ally_colorless_nonminion_mana":
            return self._filter_card_targets_for_effect(
                player, self.engine._eligible_targets(player, kind), action, effect, source_ci,
            )
        if kind == "ally_colorless_mana_token":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.base
                if target.card.type is CardType.MANA_TOKEN and self.engine._mana_color_of(target) is Color.COLORLESS
            ], action, effect, source_ci)
        if kind == "pc02_fossil_dragon":
            from zz.pc02 import is_fossil_dragon

            return self._filter_card_targets_for_effect(player, [
                target for target in player.deck[:3] if is_fossil_dragon(target)
            ], action, effect, source_ci)
        if kind == "ally_minion_base":
            return self._filter_card_targets_for_effect(
                player, self.engine._eligible_targets(player, kind), action, effect, source_ci,
            )
        if kind == "enemy_force":
            selection_source, _ = self._effect_selection_source(player, action, source_ci)
            return self._filter_targets_for_effect(self._filter_effect_targets(
                player,
                [force for force in opponent.forces if not force.destroyed],
                action,
                source_ci=source_ci,
                effect=effect,
            ), effect, source_ci=selection_source)
        if kind == "ally_force":
            selection_source, _ = self._effect_selection_source(player, action, source_ci)
            return self._filter_targets_for_effect(self._filter_effect_targets(
                player,
                [force for force in player.forces if not force.destroyed],
                action,
                source_ci=source_ci,
                effect=effect,
            ), effect, source_ci=selection_source)
        if kind == "any_force":
            selection_source, _ = self._effect_selection_source(player, action, source_ci)
            return self._filter_targets_for_effect(self._filter_effect_targets(
                player,
                [force for owner in (player, opponent) for force in owner.forces if not force.destroyed],
                action, source_ci=source_ci, effect=effect,
            ), effect, source_ci=selection_source)
        if kind == "owner_player_or_force":
            return [player] + [force for force in player.forces if not force.destroyed]
        if kind == "any_player":
            return list(self.engine.state.players)
        if kind == "ally_green_base_hand":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.hand
                if target.card.type is CardType.B_MINION and target.card.mana_color is Color.GREEN
            ], action, effect, source_ci)
        if kind == "hand_base_minion":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.hand
                if target.card.type is CardType.B_MINION
            ], action, effect, source_ci)
        if kind == "hand_card":
            return self._filter_card_targets_for_effect(player, list(player.hand), action, effect, source_ci)
        if kind == "deck_card":
            return self._filter_card_targets_for_effect(player, list(player.deck), action, effect, source_ci)
        if kind == "deck_field_minion":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.deck
                if target.card.type is CardType.F_MINION and not target.card.is_token
            ], action, effect, source_ci)
        if kind == "outside_card":
            return self.engine.outside_card_choices(effect)
        if kind == "hand_field_minion_cost_at_most_2":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.hand
                if target.card.type is CardType.F_MINION and sum(target.card.cost.values()) <= 2
            ], action, effect, source_ci)
        if kind == "trash_magic_cost_at_most_4":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.trash
                if target.card.type is CardType.MAGIC and sum(target.card.cost.values()) <= 4
            ], action, effect, source_ci)
        if kind == "trash_magic":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.trash if target.card.type is CardType.MAGIC
            ], action, effect, source_ci)
        if kind == "trash_card":
            return self._filter_card_targets_for_effect(player, list(player.trash), action, effect, source_ci)
        if kind == "enemy_trash_field_minion":
            return self._filter_card_targets_for_effect(player, [
                target for target in opponent.trash if target.card.type is CardType.F_MINION
            ], action, effect, source_ci)
        if kind == "trash_field_minion":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.trash
                if target.card.type is CardType.F_MINION
            ], action, effect, source_ci)
        if kind in ("trash_minion", "ally_trash_minion"):
            return self._filter_card_targets_for_effect(player, [
                target for target in player.trash
                if target.card.type in (CardType.B_MINION, CardType.F_MINION)
            ], action, effect, source_ci)
        if kind == "deck_base_minion":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.deck
                if target.card.type is CardType.B_MINION
            ], action, effect, source_ci)
        if kind == "hand_field_minion":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.hand if target.card.type is CardType.F_MINION
            ], action, effect, source_ci)
        if kind == "deck_minion":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.deck
                if target.card.type in (CardType.B_MINION, CardType.F_MINION)
            ], action, effect, source_ci)
        if kind == "deck_base_or_field_minion":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.deck
                if target.card.type in (CardType.B_MINION, CardType.F_MINION)
            ], action, effect, source_ci)
        if kind.startswith("top") and kind.endswith("_card") and kind[3:-5].isdigit():
            return self._filter_card_targets_for_effect(
                player, list(player.deck[:int(kind[3:-5])]), action, effect, source_ci,
            )
        if kind == "top_field_minion":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.deck[:4]
                if target.card.type is CardType.F_MINION
            ], action, effect, source_ci)
        if kind == "top2_field_minion":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.deck[:2]
                if target.card.type is CardType.F_MINION
            ], action, effect, source_ci)
        if kind == "top3_magic":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.deck[:3]
                if target.card.type is CardType.MAGIC
            ], action, effect, source_ci)
        if kind == "enemy_minion_bp_at_most_500_or_opponent_player":
            cards = [target for target in opponent.field if self.engine.effective_bp(target) <= 500]
            return self._filter_card_targets_for_effect(player, cards, action, effect, source_ci) + [opponent]
        if kind == "force_catalog":
            return list(ALL_FORCES.values())
        if kind == "top3_field_minion":
            return self._filter_card_targets_for_effect(player, [
                target for target in player.deck[:3]
                if target.card.type is CardType.F_MINION
            ], action, effect, source_ci)
        if kind == "pc02_destroy_effect_minion":
            return self._filter_card_targets_for_effect(player, [
                target for target in opponent.field
                if any(card_effect.timing is EffectTiming.ON_DESTROY for card_effect in target.card.effects)
                or any(trigger.when is TriggerTiming.ON_DESTROY for trigger in target.card.triggers)
            ], action, effect, source_ci)
        return []

    def _filter_card_targets_for_effect(
            self,
            player: Player,
            targets: list[CardInstance],
            action: Action | None,
            effect: EffectSpec | None,
            source_ci: CardInstance | None = None,
    ) -> list[CardInstance]:
        source_ci, _ = self._effect_selection_source(player, action, source_ci)
        targets = self._filter_effect_targets(player, targets, action, source_ci=source_ci, effect=effect)
        return self._filter_targets_for_effect(targets, effect, source_ci=source_ci)

    def _filter_targets_for_effect(
            self, targets: list[Any], effect: EffectSpec | None,
            *, source_ci: CardInstance | None = None,
    ) -> list[Any]:
        if effect is None:
            return targets
        matcher = effect_target_filter(self.engine, effect, source=source_ci)
        return [target for target in targets if matcher(target)]

    def _effect_selection_source(
            self,
            player: Player,
            action: Action | None,
            source_ci: CardInstance | None = None,
    ) -> tuple[CardInstance | None, AreaType | None]:
        source = source_ci
        if source is None and action is not None and action.kind == "play_card":
            try:
                source = self._play_action_card(player, action)
            except IllegalActionError:
                source = None
        if source is None:
            return None, None
        source_area = None
        if action is not None and action.kind == "play_card" and source.card.type is CardType.F_MINION:
            source_area = AreaType.FIELD
        return source, source_area

    def _filter_effect_targets(
            self,
            player: Player,
            targets: list[Any],
            action: Action | None,
            source_ci: CardInstance | None = None,
            effect: EffectSpec | None = None,
    ) -> list[Any]:
        source, source_area = self._effect_selection_source(player, action, source_ci)
        if source is not None:
            pending = self._pending_effect
            context = pending.get("context") if (
                pending and pending.get("source") is source and pending.get("effect") is effect
            ) else None
            targets = [
                target for target in targets
                if self.engine._can_effect_select(source, target, source_area=source_area, effect=effect, context=context)
            ]
        if action is None or action.kind != "play_card":
            return targets
        try:
            action_source = self._play_action_card(player, action)
        except IllegalActionError:
            return targets
        if action_source.card.type is not CardType.MAGIC:
            return targets
        return [
            target for target in targets
            if not (
                isinstance(target, CardInstance)
                and target.owner is not player
                and target.card.id == "white_08_02_01_01"
            )
        ]

    def _other_player(self, player: Player) -> Player:
        players = self.engine.state.players
        return players[1 - players.index(player)]

    def _action_label(self, action: Action) -> str:
        active = self.engine.state.active
        if action.kind == "play_card":
            iid = action.payload["iid"]
            for player in self.engine.state.players:
                for ci in player.hand:
                    if ci.iid == iid:
                        label = f"{action.kind}: {ci.card.name_jp}"
                        if "replace_field_iid" in action.payload:
                            replaced = self.engine._find(player.field, action.payload["replace_field_iid"])
                            label += f" / replace {replaced.card.name_jp}"
                        return label
        if action.kind == "play_to_base":
            iid = action.payload["iid"]
            for ci in active.hand:
                if ci.iid == iid:
                    label = f"{action.kind}: {ci.card.name_jp}"
                    if action.kind == "play_to_base" and "replace_base_iid" in action.payload:
                        replaced = self.engine._find(active.base, action.payload["replace_base_iid"])
                        label += f" / replace {replaced.card.name_jp}"
                    return label
        if action.kind == "place_colorless_mana" and "replace_base_iid" in action.payload:
            replaced = self.engine._find(active.base, action.payload["replace_base_iid"])
            return f"place colorless mana / replace {replaced.card.name_jp}"
        if action.kind == "move_card":
            ci = self.engine._find(active.base + active.field, action.payload["iid"])
            label = f"move: {ci.card.name_jp} {action.payload['direction']}"
            if "replace_field_iid" in action.payload:
                replaced = self.engine._find(active.field, action.payload["replace_field_iid"])
                label += f" / replace {replaced.card.name_jp}"
            if "replace_base_iid" in action.payload:
                replaced = self.engine._find(active.base, action.payload["replace_base_iid"])
                label += f" / replace {replaced.card.name_jp}"
            return label
        if action.kind == "bless":
            mana = self.engine._find(active.base, action.payload["mana_iid"])
            target = self.engine._find(active.field, action.payload["target_iid"])
            return f"bless: {mana.card.name_jp} -> {target.card.name_jp}"
        if action.kind == "attack":
            ci = self.engine._find(active.field, action.payload["attacker_iid"])
            return f"attack: {ci.card.name_jp}"
        if action.kind == "swap_mana_color":
            color = Color(action.payload["new_color"]).name
            return f"swap mana color: {color}"
        if action.kind == "place_colorless_mana":
            return "配置无色 Mana"
        if action.kind == "skip_mana":
            return "不放置 Mana"
        if action.kind == "flash_pass":
            return "Pass"
        if action.kind == "activate_flash_ability":
            for ci in active.field + self.engine.state.opponent.field:
                if ci.iid == action.payload["iid"]:
                    return f"Reactive: {ci.card.name_jp}"
        return action.kind.replace("_", " ")

    def _action_meta(self, action: Action) -> dict[str, Any]:
        meta = {"kind": action.kind}
        meta.update(action.payload)
        if action.kind == "play_card":
            payment = self._payment_meta_for_action(action)
            if payment:
                meta.update(payment)
        return meta

    def _payment_meta_for_action(self, action: Action) -> dict[str, Any]:
        found = self._hand_card_for_action(action)
        if found is None:
            return {}
        player, ci = found
        effective_cost = self.engine.effective_cost(player, ci)
        plan = self.engine.payment_plan(player, effective_cost, ci)
        candidates_by_iid = {
            item["iid"]: item
            for item in plan["candidates"]
        }
        candidates = []
        for base_ci in player.base:
            if base_ci.iid not in candidates_by_iid:
                continue
            candidates.append({
                "iid": base_ci.iid,
                "cardId": base_ci.card.id,
                "nameJp": base_ci.card.name_jp,
                "color": candidates_by_iid[base_ci.iid]["color"],
                "manaValue": candidates_by_iid[base_ci.iid]["manaValue"],
                "card": serialize_card(self.engine, base_ci, self.asset_index),
            })
        return {
            "paymentDefaultIids": plan["default"],
            "paymentCandidates": candidates,
            "paymentColorlessAsAny": plan["colorlessAsAny"],
            "paymentCost": {
                color.name: amount
                for color, amount in effective_cost.items()
            },
        }

    def _hand_card_for_action(self, action: Action) -> tuple[Player, CardInstance] | None:
        iid = action.payload.get("iid")
        if iid is None:
            return None
        for player in self.engine.state.players:
            for ci in player.hand:
                if ci.iid == iid:
                    return player, ci
        return None

    def _target_label(self, target: AttackTarget) -> str:
        if target.kind is AttackTargetKind.PLAYER:
            return f"Player: {target.ref.name}"
        if target.kind is AttackTargetKind.FORCE:
            return f"Force: {target.ref.force.name_jp}"
        return f"Minion: {target.ref.card.name_jp}"

    def _target_meta(self, target: AttackTarget) -> dict[str, Any]:
        if target.kind is AttackTargetKind.PLAYER:
            return {"kind": "player", "side": target.ref.side.name}
        if target.kind is AttackTargetKind.FORCE:
            return {
                "kind": "force",
                "forceId": target.ref.force.id,
                "ownerSide": target.ref.owner.side.name,
            }
        return {"kind": "minion", "cardIid": target.ref.iid}
