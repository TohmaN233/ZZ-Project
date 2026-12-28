"""Selected EX03 tactics and residual action scores for the promoted High model."""

from collections import Counter
from copy import deepcopy

import numpy as np

from zz.curve2.combat import _face_damage, _force_guard, exchange
from zz.curve2.pursuit import declared_target, has_force
from zz.curve2.tactics import _board_improved, _other_cast_payoff, attack_targets
from zz.engine import GameOver
from zz.enums import AttackTargetKind, CardType, Color, Step
from zz.rl_ai import _card_cost

from .features import BIND, DRAIN, POTION, action_features
from .trace import TraceActor, WithContext


def dead_cast(actor, e, a, source):
    ctx = getattr(e, "_flash_ctx", None)
    if not ctx or ctx[0] != "attack":
        return None
    p = e.state.players[actor.seat]
    key = source.card.id
    if key == DRAIN:
        if ctx[1].owner is not p and ctx[1] in ctx[1].owner.field and e.effective_dp(ctx[1]) > 0:
            return None
        reason = "drain"
    elif key == POTION:
        if any(u.rested and sum(u.card.cost.values()) == 2 for u in p.field):
            return None
        reason = "potion"
    else:
        return None
    return None if _other_cast_payoff(actor, e, a, True) else reason


def zero_unpaid(actor, e, u):
    """Run each declaration on a masked clone to check conditional on-attack effects."""
    if e.effective_dp(u) > 0:
        return False
    if e.required_blockers(u, e.legal_blockers(u)):
        return False
    p = e.state.active
    q = e.state.opponent
    for target in attack_targets(e, u, e.legal_attack_targets(u)):
        sim = e.clone_for_simulation()
        sim._policies[actor.seat] = deepcopy(actor)
        me, them = sim.state.active, sim.state.opponent
        attacker = sim._find(me.field, u.iid)
        dest = next(
            t
            for t in sim.legal_attack_targets(attacker)
            if t.kind is target.kind
            and (t.kind is AttackTargetKind.PLAYER or t.ref.force.id == target.ref.force.id)
        )
        try:
            sim.declare_attack(attacker, dest)
        except GameOver as fin:
            if fin.winner is not None and fin.winner.side == p.side:
                return False
            continue
        if (
            len(me.hand) > len(p.hand)
            or len(them.hand) < len(q.hand)
            or len(them.deck) < len(q.deck)
            or _board_improved(p, me)
            or _board_improved(them, q)
            or any(
                (old.flags != new.flags or (not old.rested and new.rested))
                for old in q.field
                for new in them.field
                if old.iid == new.iid
            )
        ):
            return False
        if attacker in me.field and (
            sim.effective_dp(attacker) > 0 or sim.required_blockers(attacker, sim.legal_blockers(attacker))
        ):
            return False
    return True


def resource(e, p, unit):
    card = unit.card
    value = 0.0
    for a in card.effects:
        if a.params.get("obtained_from_outside"):
            value += 3.75
        if (
            a.params.get("puts_targets_on_field")
            and a.target_kind == "trash_field_minion"
            and a.min_targets == 3
        ):
            available = sum(
                u.card.type is CardType.F_MINION
                and sum(u.card.cost.values()) == 2
                and e._card_color(u.card) in (Color.YELLOW, Color.COLORLESS)
                for u in p.trash
            )
            value += (
                7.5
                if available >= 3 and len(p.field) <= 3
                else 2.0
                if available >= 1 and len(p.field) < 5
                else -2.2
            )
    return value


def synergy(e, action, unit, p, q):
    if not unit:
        return 0.0
    typ = action.kind
    if typ == "play_to_base":
        return resource(e, p, unit)
    if typ == "play_card":
        if unit.card.type is CardType.F_MINION:
            score = 0.0
            for effect in unit.card.effects:
                if effect.target_kind in ("deck_field_minion", "deck_card") and effect.params.get(
                    "puts_targets_on_field"
                ):
                    score += 1.85 if len(p.field) <= 3 else -0.5
            if unit.card.id == "green_01_01_EX03_00" and any(
                "BS" in u.card.race_jp and not u.blessings for u in p.field
            ):
                score += 1.4
            if (
                unit.card.id == "yellow_02_01_EX03_01"
                and sum(sum(u.card.cost.values()) == 2 for u in p.field) > 0
            ):
                score += 0.85
            return score
        if unit.card.id == DRAIN:
            ctx = getattr(e, "_flash_ctx", None)
            if ctx and ctx[0] == "attack" and ctx[1].owner is q:
                hit = e.effective_dp(ctx[1])
                if hit >= 2:
                    return 2.3
        if (
            unit.card.id == BIND
            and e.state.active is p
            and any(not u.rested and e._card_color(u.card) != Color.COLORLESS for u in q.field)
        ):
            return 1.5
        if unit.card.id == POTION and sum(u.rested and sum(u.card.cost.values()) == 2 for u in p.field) >= 2:
            return 2.0
    if typ == "bless":
        target = next((v for v in p.field if v.iid == action.payload.get("target_iid")), None)
        if target:
            active = not target.rested and e.effective_dp(target) > 0
            return (
                0.55
                + (1.0 if active else 0.0)
                + 0.55 * max(0, e.effective_dp(target) - 1)
                + min(1, e.effective_bp(target) / 800)
            )
    if typ == "attack":
        if (
            unit.card.id == "red_08_01_EX03_00"
            and any(e._mana_color_of(x) is Color.RED for x in p.base)
            and any(e.effective_bp(x) <= 400 for x in q.field)
        ):
            return 2.5
        if any(t.card.id == "blue_00_00_EX03_04" for t in unit.blessings):
            return 2.0 if len(p.deck) > 7 else -2.0
    return 0.0


def pressure(e, a, p):
    return _face_damage(e, p, a, max(0, e.effective_dp(a)))


class EX03Actor(TraceActor):
    def __init__(self, weights, seed, options, trace, preferences, attributes):
        super().__init__(weights, seed, options, trace)
        self.attributes = attributes
        self.penalties = preferences["learned"]
        self.gradient = preferences["gradient"]
        self.synergy_weight = preferences["synergy"]
        self.beta = np.asarray(preferences["betas"])
        self.action_w = tuple(
            min(v, -self.penalties[key] * scale)
            for v, key, scale in zip(
                self.action_w, ("zero", "empty", "spell", "charge"), (1.0, 1.0, 1.0, 0.38)
            )
        )

    def choose_mulligan(self, e, player):
        # Retain the base policy's tie-breaking RNG consumption.
        super().choose_mulligan(e, player)
        hand = player.hand
        units = [u for u in hand if u.card.type is CardType.F_MINION]
        lands = [u for u in hand if u.card.type is CardType.B_MINION]
        need = Counter(color for u in hand for color in u.card.cost if color != Color.COLORLESS)
        lands.sort(key=lambda u: need[e._mana_color_of(u)], reverse=True)
        keep = {u.iid for u in lands[:2]}
        fix = has_force(player, "force_kon")
        colors = {e._mana_color_of(u) for u in lands[:2]}

        def ready(u):
            return fix or all(k == Color.COLORLESS or k in colors for k in u.card.cost)

        units.sort(key=lambda u: (not ready(u), _card_cost(u.card), -u.card.dp, -u.card.bp))
        for u in units:
            n = _card_cost(u.card)
            if n <= 1 or (n <= 3 and ready(u) and len(keep) < 4):
                keep.add(u.iid)
        for u in hand:
            if self.ext._has_effect_template(u.card, "exchange_player_force_life"):
                keep.add(u.iid)
        return [u for u in hand if u.iid not in keep]

    def choose_blocker(self, e, attacker, blockers):
        old = super().choose_blocker(e, attacker, blockers)
        if not blockers or not e.can_decline_block(attacker, blockers):
            return old
        target = declared_target(e, attacker)
        if not target:
            return old
        p = e.state.players[self.seat]
        face = target.kind is AttackTargetKind.PLAYER
        hit = (
            pressure(e, attacker, p)
            if face
            else max(0, e.effective_dp(attacker) - _force_guard(e, target.ref, attacker))
        )
        terms = [(u, exchange(e, attacker, u)) for u in blockers]

        def value(u):
            return 0.4 + max(0, e.effective_dp(u)) * 0.5 + e.effective_bp(u) / 660

        free = [u for u, t in terms if t.loses_attacker and not t.kills_blocker]
        if free:
            return min(free, key=value)
        incoming = sorted(
            (pressure(e, u, p) for u in attacker.owner.field if not u.rested and u is not attacker),
            reverse=True,
        )
        need = max(0, sum(incoming) - sum(incoming[: max(0, len(blockers) - 1)]))
        urgent = face and hit > 0 and p.life <= hit + need
        if urgent:
            return min(
                terms, key=lambda x: (x[1].spill, -int(x[1].loses_attacker), x[1].kills_blocker, value(x[0]))
            )[0]
        trades = [u for u, t in terms if t.loses_attacker and value(u) <= value(attacker) + 0.25]
        if trades:
            return min(trades, key=value)
        if not face and target.ref.force.id in ("force_kai", "force_rin") and target.ref.life <= hit:
            return old
        if face and hit and p.life <= hit + 2:
            return min(terms, key=lambda x: (x[1].spill, -int(x[1].loses_attacker), value(x[0])))[0]
        return old

    def choose_attack_target(self, e, attacker, targets):
        planned = self.intent
        old = super().choose_attack_target(e, attacker, targets)
        if planned or len(targets) < 2:
            return old
        ts = attack_targets(e, attacker, targets) or targets
        dst = next((t for t in ts if t.kind is AttackTargetKind.PLAYER), None)
        if dst and pressure(e, attacker, e.state.opponent) > 0:
            return dst
        return old

    def _choose(self, e, legal):
        move = super()._choose(e, legal)
        if self.auxiliary or e.state.step is not Step.MAIN:
            return move
        # The combat planner can replace the learned recommendation with an
        # attack that queues a listener but fails its actual condition. Resolve
        # each such declaration on the masked clone before committing to it.
        if move.kind == "attack":
            units = {u.iid: u for u in e.state.active.field}
            unit = units[move.payload["attacker_iid"]]
            if zero_unpaid(self, e, unit):
                keep = [
                    a
                    for a in legal
                    if a.kind != "attack" or not zero_unpaid(self, e, units[a.payload["attacker_iid"]])
                ]
                if keep:
                    move = super()._choose(e, keep)
        return move

    def _actions(self, e, legal):
        choices = super()._actions(e, legal)
        if self.auxiliary or getattr(self, "_probing", False) or len(choices) < 2:
            return choices
        own, foe = e.state.players[self.seat], e.state.players[1 - self.seat]
        units = {u.iid: u for u in (*own.hand, *own.base, *own.field)}
        flash = bool(getattr(e, "_flash_ctx", None))
        features = action_features(e, self.seat, flash, choices, self.attributes)
        adjustments = features @ self.beta * self.gradient
        out = []
        for (action, row), change in zip(choices, adjustments):
            unit = units.get(action.payload.get("iid", action.payload.get("attacker_iid")))
            delta = float(change)
            if flash and action.kind == "play_card" and unit is not None:
                reason = dead_cast(self, e, action, unit)
                if reason:
                    delta -= self.penalties[reason]
            if action.kind == "attack" and unit is not None and zero_unpaid(self, e, unit):
                delta -= self.penalties["zero"]
            delta += self.synergy_weight * synergy(e, action, unit, own, foe)
            if delta:
                updated = WithContext(row)
                updated.adjust = getattr(row, "adjust", 0.0)
                updated.delta = delta
                row = updated
            out.append((action, row))
        return out

    def _anchor(self, features):
        # Round the trace score before adding the specialist score, just as during training.
        prior = super()._anchor(features)
        if self.auxiliary or not any(hasattr(f, "delta") for f in features):
            return prior
        extra = np.asarray([getattr(f, "delta", 0.0) for f in features], dtype=np.float32)
        return (prior.astype(np.float32) + extra).astype(np.float16)
