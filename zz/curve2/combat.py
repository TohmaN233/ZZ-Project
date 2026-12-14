"""Public combat value and contingent attack sequences for Curve2.

Search scores the current visible attack window. GameSession resolves every
action, Flash, trigger and target.
Only one action and its declared target ever leave the planner.
"""

from __future__ import annotations

from copy import copy
from dataclasses import dataclass

from zz.enums import AttackTargetKind, Keyword
from zz.forces import _force_can_exert
from zz.pc01r import adjust_minion_dp_damage, battle_outcome_override
from zz.pc02 import battle_outcome_override as second_override

FACE = -1
WIN = 100.0


def _hits(bits):
    while bits:
        bit = bits & -bits
        yield bit.bit_length() - 1
        bits ^= bit


def _face_damage(engine, target, attacker, dp):
    """One-shot prevention is consumed in the search state, not on the Engine."""
    if id(target) in engine._player_damage_reduction_blocked:
        return dp
    amount = engine._force_reduced_player_damage(target, dp, attacker, "minion_dp")
    amount = adjust_minion_dp_damage(engine.state, amount, attacker)
    return max(
        0,
        amount
        - engine._yakutzork_player_damage_reduction(target)
        - engine._player_damage_reduction.get(id(target), 0),
    )


def _force_guard(engine, force, attacker):
    if id(force) in engine._force_damage_reduction_blocked:
        return 0
    timed = (
        int(r["amount"])
        for r in engine._scheduled_force_damage_reductions
        if r["player_side"] == force.owner.side.name
    )
    auras = (
        int(c.card.force_damage_reducer(c, force, attacker, "minion_dp", engine.state))
        for side in engine.state.players
        for c in side.field
        if getattr(c.card, "force_damage_reducer", None) is not None
    )
    return max(
        engine._force_damage_reduction.get(id(force), 0), max(timed, default=0), max(auras, default=0)
    )


def _worth(bp, dp):
    # Value in player-damage units. Losing the only possible guard is scored separately.
    return 0.65 + min(2.1, bp / 650) + 0.46 * dp


@dataclass(frozen=True)
class Exchange:
    cost: float
    kills_blocker: bool
    loses_attacker: bool
    spill: int


def exchange(engine, attacker, blocker):
    """Estimate a block using current stats and the Engine's battle exceptions."""
    own = attacker.owner
    bp, dp = engine.effective_bp(attacker), max(0, engine.effective_dp(attacker))
    other_bp, other_dp = engine.effective_bp(blocker), engine.effective_dp(blocker)
    android = "アンドロイド" in attacker.card.race_jp.split("|") and any(
        getattr(c.card, "pc03_android_battle_win", False) for c in own.field
    )
    override = (True, False) if android else second_override(attacker, blocker, engine.state)
    if override is None:
        override = battle_outcome_override(attacker, blocker)
    kill, lost = (bp >= other_bp, other_bp >= bp) if override is None else override
    spill = (
        max(0, dp - other_dp)
        if kill and not lost and engine.has_keyword(attacker, Keyword.PENETRATE)
        else 0
    )
    kill = kill or engine._should_death_blow_destroy(attacker, blocker, own)
    lost = lost or engine._should_death_blow_destroy(blocker, attacker, own)
    gain = 0.78 * _worth(other_bp, other_dp) if kill else 0
    loss = _worth(bp, dp) if lost else 0
    return Exchange(loss - gain, kill, lost, spill)


@dataclass(frozen=True)
class Attacker:
    iid: int
    dp: int
    face: int
    after_kai: int
    can_face: bool
    forces: tuple[tuple[int, int], ...]
    blocks: int
    forced: int
    can_defend: bool
    refresh: bool
    exchanges: dict[int, Exchange]


@dataclass(frozen=True)
class Decision:
    attacker: int
    target: int
    score: float


class CombatValue:
    """Score ending a line, including retaliation, race to lethal and deck exhaustion."""

    def __init__(self, engine):
        own, enemy = engine.state.active, engine.state.opponent
        self.life = own.life
        self.opponent_life = enemy.life
        self.remaining = len(own.deck)
        self.urgent = self.remaining <= 7 and self.remaining < len(enemy.deck)
        self.behind = self.life + 2 < enemy.life
        self.race = 1.0 + (0.55 if self.urgent else 0.0) + (0.15 if self.behind else 0.0)
        self.safety = 0.25 if self.remaining <= 1 and self.urgent else 1.0
        self.counter = []
        self.free_hits = []
        kai = any(f.force.id == "force_kai" and _force_can_exert(f) for f in own.forces)
        for unit in enemy.field:
            dp = max(0, engine.effective_dp(unit) - int(kai))
            self.counter.append(dp)
            self.free_hits.append(
                engine.has_keyword(unit, Keyword.UNBLOCKABLE) or "unblockable" in unit.flags
            )
        self.guards = set()
        self.refresh = set()
        wheel = any(f.force.id == "force_rin" and _force_can_exert(f) for f in own.forces)
        for unit in own.field:
            if engine.has_keyword(unit, Keyword.CANNOT_BLOCK) or engine._action_restricted(unit, "block"):
                continue
            if (
                wheel
                and not unit.card.is_token
                and not engine._minion_activation_locked(unit)
                and not engine._action_restricted(unit, "refresh")
            ):
                self.refresh.add(unit.iid)
            if not unit.rested or unit.iid in self.refresh:
                self.guards.add(unit.iid)
        self.risk_cache = {}
        self.exposed = set()
        self.full = (1 << len(enemy.field)) - 1
        self.initial_risk = self.retaliation(self.full, len(self.guards))
        self.mana = sum(not c.rested for c in enemy.base)
        self.hand = len(enemy.hand)

    def retaliation(self, alive, guards):
        key = (alive, guards)
        if key not in self.risk_cache:
            # A blocker covers one combat, not its own DP. Assume next-turn refresh
            # of attackers, but count a surviving attacker even if it blocked now.
            direct = sum(self.counter[j] for j in _hits(alive) if self.free_hits[j])
            possible = sorted(
                (self.counter[j] for j in _hits(alive) if not self.free_hits[j]), reverse=True
            )
            damage = direct + sum(possible[guards:])
            lethal = damage >= self.life
            if lethal:
                self.exposed.add(key)
            risk = (
                0.62 * damage
                + (4.2 if lethal else 0)
                + (1.1 if damage == self.life - 1 and damage else 0)
            )
            if guards == 0 and self.counter and any(self.counter[j] for j in _hits(alive)):
                risk += 0.45
            self.risk_cache[key] = risk * self.safety
        return self.risk_cache[key]

    def exposes_lethal(self, iid):
        if iid not in self.guards or iid in self.refresh:
            return False
        guards = len(self.guards)
        self.retaliation(self.full, guards - 1)
        return (self.full, guards) not in self.exposed and (self.full, guards - 1) in self.exposed

    def stop(self, life, alive, guards):
        if life <= 0:
            return WIN
        damage = self.opponent_life - life
        advance = damage * self.race
        if self.opponent_life > 2 and life <= 2:
            advance += 0.72
        return advance + self.initial_risk - self.retaliation(alive, guards)

    def force_score(self, fid, before, after):
        # A broken Force grants the defender access to new cards and mana.
        broken = before > 0 and after == 0
        utility = {
            "force_kai": 2.8,
            "force_rin": 2.05,
            "force_so2": 1.55,
            "force_e": 1.65,
            "force_so": 1.55,
        }.get(fid, 1.1)
        return (before - after) * (0.26 if fid == "force_kai" else 0.14) + (
            utility - 0.9 if broken else 0.0
        )


class CombatPlanner:
    """Finite adversarial search. Recompute after each resolved action, including passes."""

    def __init__(self, engine, actions):
        self.value = CombatValue(engine)
        own, rival = engine.state.active, engine.state.opponent
        self.forces = tuple(f.force.id for f in rival.forces)
        self.force_life = tuple(0 if f.destroyed else f.life for f in rival.forces)
        self.kai = next(
            (j for j, f in enumerate(rival.forces) if f.force.id == "force_kai" and _force_can_exert(f)),
            None,
        )
        # Preview the defender losing Kai without mutating any shared Force or
        # removing a different source of damage reduction.
        without_kai = engine
        if self.kai is not None:
            without_kai = copy(engine)
            owner = id(rival.forces[self.kai])
            without_kai._passive_modifiers = [
                (kind, fn)
                for kind, fn in engine._passive_modifiers
                if getattr(fn, "_force_iid", None) != owner
            ]
        self.shield = rival.side.name in engine._next_player_life_damage_prevention
        self.attackers = []
        self.cache = {}
        self.root = []
        units = {c.iid: c for c in own.field}
        slots = {c.iid: i for i, c in enumerate(rival.field)}
        by_force = {id(f): j for j, f in enumerate(rival.forces)}
        replies = 0
        for action in actions:
            if action.kind != "attack":
                continue
            a = units[action.payload["attacker_iid"]]
            dp = max(0, engine.effective_dp(a))
            targets = engine.legal_attack_targets(a)
            can_face = any(t.kind is AttackTargetKind.PLAYER for t in targets)
            forces = tuple(
                (by_force[id(t.ref)], _force_guard(engine, t.ref, a))
                for t in targets
                if t.kind is AttackTargetKind.FORCE
            )
            blocks = engine.legal_blockers(a)
            mandatory = engine.required_blockers(a, blocks)
            mask = sum(1 << slots[b.iid] for b in blocks)
            required = sum(1 << slots[b.iid] for b in mandatory)
            exchanges = {slots[b.iid]: exchange(engine, a, b) for b in blocks}
            face = _face_damage(engine, rival, a, dp)
            restored = face if self.kai is None else _face_damage(without_kai, rival, a, dp)
            self.attackers.append(
                Attacker(
                    a.iid,
                    dp,
                    face,
                    restored,
                    can_face,
                    forces,
                    mask,
                    required,
                    a.iid in self.value.guards,
                    a.iid in self.value.refresh,
                    exchanges,
                )
            )
            replies += (len(forces) + int(can_face)) * (1 + len(blocks))
        self.depth = min(len(self.attackers), 4 if replies <= 12 else 3 if replies <= 30 else 2)

    def _hit(self, a, target, amount, life, forces, shield):
        if target == FACE:
            # Preview full damage or penetration at the current visible reduction.
            face = a.after_kai if self.kai is not None and not forces[self.kai] else a.face
            damage = max(0, amount - (a.dp - face))
            if amount > 0 and shield:
                return life, forces, False, 0.0
            return life - damage, forces, shield, 0.0
        before = forces[target]
        new_hp = max(0, before - max(0, amount - dict(a.forces)[target]))
        new = forces[:target] + (new_hp,) + forces[target + 1 :]
        return life, new, shield, self.value.force_score(self.forces[target], before, new_hp)

    def _line(self, left, fresh, alive, guards, life, forces, shield, depth):
        # 'fresh' tracks all unspent blockers, 'alive' also includes the exhausted
        # survivors that threaten a counterattack. They have different lifetimes.
        if life <= 0:
            return WIN
        if not left or not depth:
            return self.value.stop(life, alive, guards)
        state = (left, fresh, alive, guards, life, forces, shield)
        if state in self.cache:
            return self.cache[state]
        best = self.value.stop(life, alive, guards)
        root = depth == self.depth
        for i in _hits(left):
            a = self.attackers[i]
            other = left ^ (1 << i)
            blocks = fresh & a.blocks
            required = blocks & a.forced
            targets = ([FACE] if a.can_face else []) + [j for j, _ in a.forces if forces[j]]
            for target in targets:
                worst = float("inf")
                stop_guard = guards - int(a.can_defend and not a.refresh)
                if not required:
                    hp, ends, protected, bonus = self._hit(a, target, a.dp, life, forces, shield)
                    worst = bonus + self._line(
                        other, fresh, alive, stop_guard, hp, ends, protected, depth - 1
                    )
                for j in _hits(required or blocks):
                    if not root and worst <= best:
                        break
                    bit = 1 << j
                    ex = a.exchanges[j]
                    remaining = alive ^ bit if ex.kills_blocker else alive
                    defended = guards - int(a.can_defend and (ex.loses_attacker or not a.refresh))
                    hp, ends, protected, bonus = life, forces, shield, 0.0
                    if ex.spill:
                        hp, ends, protected, bonus = self._hit(a, target, ex.spill, life, forces, shield)
                    score = (
                        bonus
                        - ex.cost
                        + self._line(
                            other, fresh ^ bit, remaining, defended, hp, ends, protected, depth - 1
                        )
                    )
                    worst = min(worst, score)
                if root:
                    self.root.append(Decision(a.iid, target, worst))
                best = max(best, worst)
        self.cache[state] = best
        return best

    def plans(self):
        if not self.attackers:
            return []
        if not self.root:
            p = self.value
            self._line(
                (1 << len(self.attackers)) - 1,
                p.full,
                p.full,
                len(p.guards),
                p.opponent_life,
                self.force_life,
                self.shield,
                self.depth,
            )
        return self.root

    def losing_openers(self):
        """Find one-sided losses with no compensating continuation over holding."""
        risky = {
            a.iid
            for a in self.attackers
            if any(
                a.exchanges[j].loses_attacker and not a.exchanges[j].kills_blocker
                for j in _hits(a.forced or a.blocks)
            )
        }
        if not risky:
            return set()
        # On wide boards the search can stop before the last attacker. Don't
        # suppress a real overload just because that last hit is out of view.
        face = [a for a in self.attackers if a.can_face and a.face > 0 and a.blocks]
        if len(face) > self.depth:
            blockers = 0
            for a in face:
                blockers |= a.blocks
            if len(face) > blockers.bit_count():
                risky.difference_update(a.iid for a in face)
        return risky.difference(plan.attacker for plan in self.plans() if plan.score >= 0)
