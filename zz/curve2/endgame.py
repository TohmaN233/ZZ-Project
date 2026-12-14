"""Score short, legal variations under a single visible-seat determinization.

Use only after the seat adapter has masked the hand, both libraries and the RNG.
Clones get a fixed proxy opponent, never a reference to live opponent state.
"""

from __future__ import annotations

from copy import deepcopy

import numpy as np

from zz.engine import GameOver
from zz.enums import AttackTargetKind, Step

from .policy import ActorPolicy
from .position import position
from .pursuit import PursuitPolicy
from .tactics import candidates


class ValuePolicy(PursuitPolicy):
    def configure(self, options):
        super().configure(options)
        self.value_net = options.get("value_net")
        self.expanded = 0
        self.window = None
        self.auxiliary = False

    def __deepcopy__(self, memo):
        other = super().__deepcopy__(memo)
        other.auxiliary = True
        return other

    def evaluate_board(self, engine):
        mean, scale, w, b = self.value_net
        z = (np.asarray(position(engine, self.seat)) - mean) / scale
        return float(np.clip(z, -4, 4) @ w + b)

    def _after(self, engine, action, steps=0):
        if action.kind == "end_turn":
            return self.evaluate_board(engine)
        sim = engine.clone_for_simulation()
        mover = deepcopy(self)
        rival = deepcopy(self.base)
        sim._policies = [mover, rival] if self.seat == 0 else [rival, mover]
        try:
            sim.apply(action)
            for _ in range(steps):
                if sim.state.active_idx != self.seat or sim.state.step is not Step.MAIN:
                    break
                child = ActorPolicy._choose(mover, sim, candidates(mover, sim, sim.legal_actions()))
                if child.kind not in ("play_card", "move_card", "bless"):
                    break
                sim.apply(child)
            return self.evaluate_board(sim)
        except GameOver as end:
            return self._terminal(end)

    def _choose(self, engine, legal):
        move = super()._choose(engine, legal)
        if self.auxiliary or self.value_net is None or engine.state.step is not Step.MAIN:
            return move
        if engine.state.turn != self.window:
            self.window = engine.state.turn
            self.expanded = 0
        if self.expanded >= self.cfg.get("limit", 2) or self.intent is not None:
            return move
        p, q = engine.state.active, engine.state.opponent
        if min(len(q.deck), len(p.deck)) <= 4:
            return move
        choices = []
        mode = self.cfg["review"]
        margin = self.cfg.get("margin", 0.32)
        follow = 0
        if move.kind == "play_card" and "p" in mode and engine.state.turn <= 6:
            cards = {c.iid: c for c in p.hand}
            # Search a different first summon, not a different way of paying for it.
            others = [
                a
                for a in legal
                if a.kind == "play_card"
                and a.payload["iid"] != move.payload["iid"]
                and not a.payload.get("replace_field_iid")
            ]
            if others:
                choices = [
                    max(
                        others,
                        key=lambda a: (cards[a.payload["iid"]].card.dp, cards[a.payload["iid"]].card.bp),
                    )
                ]
                follow = 2
        elif move.kind == "move_card" and "m" in mode:
            alternatives = [a for a in legal if a.kind != "move_card"]
            if alternatives:
                choices = [self._select(self._actions(engine, alternatives))]
                follow = 1
        elif move.kind == "end_turn" and "a" in mode:
            attackers = {a.payload["attacker_iid"]: a for a in legal if a.kind == "attack"}
            face = [
                c
                for c in p.field
                if c.iid in attackers
                and engine.effective_dp(c) > 0
                and any(t.kind is AttackTargetKind.PLAYER for t in engine.legal_attack_targets(c))
            ]
            if face:
                face.sort(key=lambda c: (engine.effective_dp(c), engine.effective_bp(c)), reverse=True)
                choices = [attackers[c.iid] for c in face[:2]]
                margin = min(margin, 0.16)
        if not choices:
            return move
        self.expanded += 1
        self.stats["compare"] += 1
        before = self._after(engine, move, follow)
        score, idx = max((self._after(engine, alt, follow), i) for i, alt in enumerate(choices))
        if score - before > margin:
            self.stats["replace_" + move.kind] += 1
            return choices[idx]
        return move
