"""Opening curve and combat extensions to a frozen PPO actor in a masked arena.

No format, opponent label or fixture identity is consumed by this policy. A
caller supplies the same options for every deck, seat, and difficulty.
"""

from __future__ import annotations

from collections import Counter
from copy import copy

from zz.enums import AttackTargetKind, CardType, Color, Step
from zz.forces import _force_can_exert
from zz.rl_ai import _card_cost

from .combat import FACE, WIN, CombatPlanner
from .policy import ActorPolicy
from .tactics import attack_targets


def has_force(p, name):
    return any(f.force.id == name and _force_can_exert(f) for f in p.forces)


def declared_target(e, a):
    ctx = getattr(e, "_blocker_selection_context", None)
    if ctx and ctx.get("attacker") is a:
        return ctx["target"]
    flash = getattr(e, "_flash_ctx", None)
    if flash and len(flash) == 3 and flash[0] == "attack" and flash[1] is a:
        return flash[2]
    return None


class PursuitPolicy(ActorPolicy):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.configure({})

    def configure(self, options):
        self.cfg = dict(options)
        self.stats = Counter()
        self.intent = None

    def __deepcopy__(self, memo):
        other = super().__deepcopy__(memo)
        other.configure(self.cfg)
        return other

    def choose_mulligan(self, engine, player):
        model = super().choose_mulligan(engine, player)
        style = self.cfg.get("opening")
        if not style:
            return model
        hand = player.hand
        bases = [c for c in hand if c.card.type is CardType.B_MINION]
        needs = Counter(k for c in hand for k in c.card.cost if k != Color.COLORLESS)
        bases.sort(key=lambda x: needs[engine._mana_color_of(x)], reverse=True)
        fix = has_force(player, "force_kon")
        ready = {engine._mana_color_of(x) for x in bases[:2]}

        def suitable(c):
            return fix or all(k == Color.COLORLESS or k in ready for k in c.card.cost)

        retain = {
            c.iid for c in hand if self.ext._has_effect_template(c.card, "exchange_player_force_life")
        }
        if bases or fix or style == "selective":
            retain.update(c.iid for c in bases[:2])
            cheap = [c for c in hand if c.card.type is CardType.F_MINION and _card_cost(c.card) <= 1]
            if style == "selective":
                cheap = [c for c in cheap if suitable(c)]
            retain.update(c.iid for c in cheap)
            if len(retain) >= 2:
                mid = [
                    c
                    for c in hand
                    if c.card.type is CardType.F_MINION
                    and 2 <= _card_cost(c.card) <= 3
                    and (style != "selective" or suitable(c))
                ]
                if mid:
                    retain.add(max(mid, key=lambda x: (x.card.dp > 0, x.card.bp)).iid)
        out = [c for c in hand if c.iid not in retain]
        if {c.iid for c in model} != {c.iid for c in out}:
            self.stats["redraw"] += 1
        return out

    def choose_blocker(self, e, attacker, blockers):
        if not self.cfg.get("defend") or not blockers:
            return super().choose_blocker(e, attacker, blockers)
        target = declared_target(e, attacker)
        if target is None or target.kind is not AttackTargetKind.FORCE:
            return super().choose_blocker(e, attacker, blockers)
        # A web duel exposes the target in the current Flash window. Give the
        # action scorer the same view as it receives from Engine.apply.
        view = copy(e)
        view._blocker_selection_context = {"target": target, "attacker": attacker}
        model = super().choose_blocker(view, attacker, blockers)
        if not e.can_decline_block(attacker, blockers):
            return model
        self.stats["against_force"] += 1
        if model is not None and e.effective_bp(model) < e.effective_bp(attacker):
            would_break = target.ref.life <= e.effective_dp(attacker)
            if would_break and target.ref.force.id in ("force_rin", "force_kai"):
                return model
            if not e._should_death_blow_destroy(
                model, attacker, attacker.owner
            ) and not self.ext._card_has_on_destroy_effect(model.card):
                self.stats["conserve"] += 1
                return None
        return model

    def _attack_later(self, e, unit):
        mode = self.cfg.get("conserve")
        if not mode or self.ext._card_has_attack_payoff(unit.card):
            return False
        targets = e.legal_attack_targets(unit)
        if any(t.kind is AttackTargetKind.PLAYER for t in targets):
            return False
        if mode == "all":
            return True
        p, q = e.state.active, e.state.opponent
        if has_force(p, "force_rin") and not unit.card.is_token:
            return False
        if any(
            t.kind is AttackTargetKind.FORCE and t.ref.force.id in ("force_kai", "force_rin")
            for t in targets
        ):
            return False
        if mode == "phoenix" and not has_force(p, "force_so2"):
            return False
        can_finish_after_force_break = (
            sum(not f.destroyed for f in q.forces) == 1
            and any(
                t.ref.life <= e.effective_dp(unit) for t in targets if t.kind is AttackTargetKind.FORCE
            )
            and sum(e.effective_dp(x) for x in p.field if not x.rested and x is not unit) >= q.life
        )
        return not can_finish_after_force_break

    def _hold_base(self, e, move, unit):
        mode = self.cfg.get("movement")
        if not mode:
            return False
        p, q = e.state.active, e.state.opponent
        if move.payload["direction"] == "base_to_field":
            return mode != "back" and unit.rested and e.effective_dp(unit) < 2 and len(p.base) <= 5
        if mode == "out" or unit.rested or (_card_cost(unit.card) <= 1 and len(p.base) < 5):
            return False
        return (
            e.effective_dp(unit) >= 1
            and e.effective_bp(unit) >= 300
            or len(p.base) >= 5
            and len(q.field) >= len(p.field)
        )

    def _adjust(self, engine, legal, model):
        if model.kind not in ("move_card", "attack"):
            return model
        own = engine.state.active
        units = {u.iid: u for u in (*own.base, *own.field)}

        def keep(move):
            if move.kind == "attack":
                return not self._attack_later(engine, units[move.payload["attacker_iid"]])
            if move.kind == "move_card":
                return not self._hold_base(engine, move, units[move.payload["iid"]])
            return True

        if keep(model):
            return model
        available = [a for a in legal if keep(a)]
        if not available:
            return model
        self.stats["delay_" + model.kind] += 1
        return self._select(self._actions(engine, available))

    def _choose(self, engine, legal):
        self.intent = None
        model = super()._choose(engine, legal)
        if engine.state.step is not Step.MAIN:
            return model
        move = self._adjust(engine, legal, model)
        finish = self.cfg.get("finish")
        if not finish:
            return move
        own, rival = engine.state.active, engine.state.opponent
        attacks = {x.payload["attacker_iid"]: x for x in legal if x.kind == "attack"}
        if not attacks:
            return move
        can_win = sum(max(0, engine.effective_dp(x)) for x in own.field if x.iid in attacks) >= rival.life
        if not can_win and (finish == "lethal" or move.kind not in ("attack", "end_turn")):
            return move
        planner = CombatPlanner(engine, legal)
        plans = planner.plans()
        if not plans:
            return move
        prior = move.payload.get("attacker_iid")
        best = max(plans, key=lambda x: (x.score, x.attacker == prior, x.target == FACE))
        lethal = best.score > WIN / 2
        if not lethal:
            if finish == "lethal" or move.kind not in ("attack", "end_turn") or best.target != FACE:
                return move
            threshold = 0.35 if planner.value.urgent else 1.18
            if best.score <= threshold:
                return move
            if prior is not None:
                old = max(x.score for x in plans if x.attacker == prior)
                if best.score - old < 0.85:
                    return move
        if best.attacker != prior:
            self.stats["finish" if lethal else "pressure"] += 1
        self.intent = (engine.state.turn, best.attacker, best.target)
        return attacks[best.attacker]

    def choose_attack_target(self, engine, attacker, targets):
        targets = attack_targets(engine, attacker, targets) or targets
        selected = super().choose_attack_target(engine, attacker, targets)
        plan, self.intent = self.intent, None
        if plan is None or plan[:2] != (engine.state.turn, attacker.iid):
            return selected
        for t in targets:
            is_face = plan[2] == FACE and t.kind is AttackTargetKind.PLAYER
            is_force = plan[2] >= 0 and t.ref is engine.state.opponent.forces[plan[2]]
            if is_face or is_force:
                if t is not selected:
                    self.stats["redirect"] += 1
                return t
        return selected
