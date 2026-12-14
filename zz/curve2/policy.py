"""CPU inference and legal action representations for the Curve2 actor."""

from __future__ import annotations

import math
import random
import zlib
from functools import lru_cache

import numpy as np

from zz.rl_ai import tactical_action_prior, target_selection_prior

from .tactics import bp_target, candidates, forced_block_target

DIMS = 192


@lru_cache(maxsize=32768)
def slot(key):
    code = zlib.crc32(key.encode())
    return code % DIMS, 1 if code & (1 << 31) else -1


def encode(rows):
    out = np.zeros((len(rows), DIMS), np.float32)
    for i, features in enumerate(rows):
        for key, raw in features.items():
            if raw:
                j, sign = slot(key)
                value = max(-16.0, min(16.0, float(raw)))
                out[i, j] += sign * math.copysign(math.log1p(abs(value)), value)
    # The learner uses the exact same quantization as the actor.
    return np.clip(out, -5, 5).astype(np.float16)


class ActorPolicy:
    """Frozen PPO residual over the public normal policy, on legal moves only."""

    def __init__(self, weights, seed):
        from zz.ai_registry import resolve_battle_policy

        self.weights = weights
        self.seat = None
        self.rng = random.Random(seed)
        self.base = resolve_battle_policy("normal", seed=seed).policy
        self.ext = self.base.extractor

    def choose_mulligan(self, engine, player):
        return self.base.choose_mulligan(engine, player)

    def __deepcopy__(self, memo):
        import copy

        clone = copy.copy(self)
        memo[id(self)] = clone
        clone.rng = copy.deepcopy(self.rng, memo)
        clone.base = copy.deepcopy(self.base, memo)
        clone.ext = clone.base.extractor
        return clone

    def _anchor(self, features):
        raw = np.asarray(
            [
                s["total"] + 1.35 * tactical_action_prior(f) + 0.65 * target_selection_prior(f)
                for f, s in zip(features, self.base._score_breakdowns(features))
            ],
            np.float32,
        )
        relative = np.maximum(0.0, raw.max() - raw)
        return (-1.55 * np.log1p(relative)).astype(np.float16)

    def _select(self, choices):
        if len(choices) == 1:
            return choices[0][0]
        values, features = zip(*choices)
        prior = self._anchor(features).astype("f")
        raw = encode(features).astype("f")
        hidden = np.tanh(raw @ self.weights["projection"] + self.weights["bias"])
        scores = prior + hidden @ self.weights["actor"] + raw @ self.weights["skip"]
        ties = np.flatnonzero(scores == scores.max())
        return values[int(ties[self.rng.randrange(len(ties))])]

    def _actions(self, engine, legal):
        me = engine.state.players[self.seat]
        choices = self.ext.features_for_actions(engine, me, legal)
        instances = {c.iid: c for c in (*me.hand, *me.base, *me.field)}
        hits = None
        for action, f in choices:
            unit = instances.get(action.payload.get("iid", action.payload.get("attacker_iid")))
            if unit:
                # The shared model counts every ready body, including 0-DP
                # declarations and attacks already ruled out by the planner.
                if f.get("attack_multi_attacker_pressure_outnumbers_blockers"):
                    if hits is None:
                        hits = sum(
                            engine.effective_dp(instances[a.payload["attacker_iid"]]) > 0
                            for a in legal
                            if a.kind == "attack"
                        )
                    if hits <= len(engine.legal_blockers(unit)):
                        del f["attack_multi_attacker_pressure_outnumbers_blockers"]
                card = unit.card
                f["id:" + action.kind + ":" + card.id] = 1.0
                for effect in card.effects:
                    f["effect:" + action.kind + ":" + str(effect.template_id)] = 1.0
        return choices

    def choose(self, engine):
        return self._choose(engine, candidates(self, engine, engine.legal_actions()))

    def _choose(self, engine, actions):
        if len(actions) == 1:
            return actions[0]
        return self._select(self._actions(engine, actions))

    def _terminal(self, end):
        return (
            0.0
            if end.winner is None
            else (1000.0 if end.winner.side.name == ("P1", "P2")[self.seat] else -1000.0)
        )

    def choose_flash(self, engine, legal):
        legal = candidates(self, engine, legal, flash=True)
        return legal[0] if len(legal) == 1 else self._select(self._actions(engine, legal))

    def choose_blocker(self, engine, attacker, blockers):
        if not blockers:
            return None
        p = engine.state.players[self.seat]
        choices = [(None, self.ext.features_for_no_blocker(engine, p, attacker))]
        choices.extend((c, self.ext.features_for_blocker(engine, p, attacker, c)) for c in blockers)
        return self._select(choices)

    def choose_attack_target(self, engine, attacker, targets):
        if len(targets) == 1:
            return targets[0]
        p = engine.state.players[self.seat]
        return self._select(
            [(c, self.ext.features_for_attack_target(engine, p, attacker, c)) for c in targets]
        )

    def choose_target(self, engine, kind, min_n, max_n, eligible):
        if not eligible or max_n <= 0:
            return []
        if min_n >= len(eligible):
            return list(eligible)
        if kind == "enemy_minion" and min_n == max_n == 1:
            target = forced_block_target(engine, eligible) or bp_target(engine, eligible)
            if target is not None:
                return [target]
        p = engine.state.players[self.seat]
        choices = [(c, self.ext.features_for_generic_target(engine, p, kind, c)) for c in eligible]
        result = []
        while choices and len(result) < max_n:
            available = list(choices)
            if len(result) >= min_n:
                stop = dict(self.ext.state_features(engine, p))
                stop["target_stop:" + kind] = 1.0
                available.append((None, stop))
            selected = self._select(available)
            if selected is None:
                break
            result.append(selected)
            choices = [(c, f) for c, f in choices if c is not selected]
        return result
