"""Preferences learned from recorded actions and targets, evaluated inside the seat mask."""

from __future__ import annotations

from copy import deepcopy

import numpy as np

from zz.curve2.combat import CombatPlanner, _face_damage, exchange
from zz.curve2.endgame import ValuePolicy
from zz.curve2.tactics import (
    _board_improved,
    _missing_minion_targets,
    _other_cast_payoff,
    _temporary_bp_only,
    attack_targets,
    candidates,
)
from zz.engine import GameOver
from zz.enums import AttackTargetKind, CardType, Step
from zz.model import Action, CardInstance
from zz.pc01 import _basic_control_current

from . import combo

NAMES = ("no_damage", "empty_target", "unspent_temporary_bp", "unfavourable_exchange")
TARGETS = ("ally_buff", "removes_attacker", "removes_enemy", "readies_ally", "draw_for_ally")
ZERO = (0.0,) * len(NAMES)


def _lethal_attacker(e, seat):
    """Only interrupt the actor when the declared hit beats every legal block."""
    flash = getattr(e, "_flash_ctx", None)
    if not flash or len(flash) != 3 or flash[0] != "attack" or seat == e.state.active_idx:
        return None
    attacker = e.latest_morph_successor(flash[1])
    target = getattr(e, "_pc02_attack_target_override", flash[2])
    defender = e.state.players[seat]
    if (
        target.kind is not AttackTargetKind.PLAYER
        or target.ref is not defender
        or attacker not in e.state.active.field
        or defender.side.name in e._next_player_life_damage_prevention
    ):
        return None
    if _face_damage(e, defender, attacker, e.effective_dp(attacker)) < defender.life:
        return None
    blockers = e.legal_blockers(attacker)
    for blocker in e.required_blockers(attacker, blockers) or blockers:
        spill = exchange(e, attacker, blocker).spill
        if _face_damage(e, defender, attacker, spill) < defender.life:
            return None
    return attacker


def target_features(e, seat, kind, eligible):
    contract = getattr(e, "_effect_target_contract", None)
    if not contract or not eligible:
        return None
    source, effect, _ = contract
    own = e.state.players[seat]
    if (
        not isinstance(source, CardInstance)
        or source.owner is not own
        or source.card.type is not CardType.MAGIC
    ):
        return None
    if not all(isinstance(u, CardInstance) and u in u.owner.field for u in eligible):
        return None
    params = effect.params
    current = effect.fn is _basic_control_current
    if (
        kind == "any_minion"
        and params.get("target_role") == "beneficial"
        and (current or params.get("bp_delta", 0) > 0)
    ):
        return [
            (
                int(u.owner is own),
                0,
                0,
                int(
                    u.owner is own
                    and u.rested
                    and own is not e.state.active
                    and params.get("defensive_reactive", False)
                ),
                int(current and u.owner is own and len(own.deck) > 1 and "マーフォーク" in u.card.race_jp),
            )
            for u in eligible
        ]
    flash = getattr(e, "_flash_ctx", None)
    if (
        kind == "enemy_minion"
        and own is not e.state.active
        and flash
        and flash[0] == "attack"
        and _temporary_bp_only(source.card)
        and params.get("bp_delta", 0) < 0
    ):
        effects = source.card.effects
        if effect not in effects:
            return None
        reduction = -sum(
            e._effect_modified_bp_delta(x.params.get("bp_delta", 0)) for x in effects[effects.index(effect) :]
        )
        return [
            (
                0,
                int(u is flash[1] and e.effective_bp(u) <= reduction),
                int(e.effective_bp(u) <= reduction),
                0,
                0,
            )
            for u in eligible
        ]
    return None


def zero_unpaid(actor, e, u):
    """Run each declaration on a masked clone to check conditional on-attack effects."""
    if e.effective_dp(u) > 0:
        return False
    if e.required_blockers(u, e.legal_blockers(u)):
        return False
    p = e.state.active
    q = e.state.opponent
    verify_damage = actor.combo is not None and not actor.combo.once
    for target in attack_targets(e, u, e.legal_attack_targets(u)):
        sim = combo.clone(e) if verify_damage else e.clone_for_simulation()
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
            if (
                verify_damage and attacker in me.field
                and attacker.battle_dp_mod > u.battle_dp_mod
                and dest.kind in (AttackTargetKind.PLAYER, AttackTargetKind.FORCE)
                and not sim.legal_blockers(attacker)
            ):
                # A battle-only bonus vanishes even when a Force absorbs the
                # whole hit. Check the actual unblocked outcome before counting
                # a board improvement. Spending a one-use shield still matters.
                shield = them.side.name in sim._next_player_life_damage_prevention
                sim.resolve_attack_after_flash(attacker, dest, None)
                if shield and them.side.name not in sim._next_player_life_damage_prevention:
                    return False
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


def _unspent_reduction(actor, e, action, flash, *, verify_follow=False):
    """Check the actual cost, outcome and remaining options without looking at a future trace."""
    seat = actor.seat
    us, them = e.state.players[seat], e.state.players[1 - seat]
    sim = e.clone_for_simulation()
    proxy = deepcopy(actor)
    proxy._probing = True
    sim._policies[seat] = proxy
    try:
        if flash:
            sim.apply_flash_action(sim.state.players[seat], action)
        else:
            sim.apply(action)
    except GameOver:
        return False
    after, enemy = sim.state.players[seat], sim.state.players[1 - seat]
    if (
        {c.iid for c in them.field} - {c.iid for c in enemy.field}
        or len(after.hand) >= len(us.hand)
        or len(enemy.deck) < len(them.deck)
        or len(enemy.hand) < len(them.hand)
        or _board_improved(us, after)
        or enemy.life < them.life
        or any(
            new.life < old.life or (new.rested and not old.rested)
            for old, new in zip(them.forces, enemy.forces)
        )
        or any(
            u.rested and not old.rested or u.dp < old.dp
            for u in enemy.field
            for old in them.field
            if u.iid == old.iid
        )
    ):
        return False
    if flash:
        if any(m.kind != "flash_pass" for m in sim.legal_flash_actions(after)):
            return False
        # A blocker, a combat trick, or a live attack can make a nonlethal
        # reduction useful. Leave such windows to the existing combat policy.
        if e.state.active_idx == seat:
            return False
        ctx = getattr(sim, "_flash_ctx", None)
        return bool(
            ctx
            and ctx[0] == "attack"
            and ctx[1] in enemy.field
            and not after.field
            and not sim.legal_blockers(ctx[1])
        )
    legal = sim.legal_actions()
    if any(
        m.kind in ("play_card", "bless")
        or (m.kind == "move_card" and (verify_follow or m.payload.get("direction") == "base_to_field"))
        for m in legal
    ):
        return False
    # With no further casts to explore, the same combat filter as the live
    # decision can run without recursing into another spell evaluation.
    if verify_follow:
        legal = candidates(proxy, sim, legal)
    return not any(m.kind == "attack" for m in legal)


def context(actor, e, legal):
    seat = actor.seat
    own = e.state.players[seat]
    flash = bool(getattr(e, "_flash_ctx", None))
    hand = {u.iid: u for u in own.hand}
    units = {u.iid: u for u in own.field}
    attacks = [m for m in legal if m.kind == "attack"]
    hits = sum(e.effective_dp(units[m.payload["attacker_iid"]]) > 0 for m in attacks)
    risky = None
    data = []
    for m in legal:
        features = list(ZERO)
        if m.kind == "attack":
            u = units[m.payload["attacker_iid"]]
            if e.effective_dp(u) <= 0:
                features[0] = float(not attack_targets(e, u, e.legal_attack_targets(u)))
            else:
                blockers = e.legal_blockers(u)
                forced = e.required_blockers(u, blockers)
                if hits <= len(blockers) and not forced:
                    trades = [exchange(e, u, b) for b in blockers]
                    if any(t.loses_attacker and not t.kills_blocker for t in trades):
                        if risky is None:
                            risky = CombatPlanner(e, legal).losing_openers()
                        features[3] = float(u.iid in risky)
        elif m.kind == "play_card" and hand[m.payload["iid"]].card.type is CardType.MAGIC:
            u = hand[m.payload["iid"]]
            if _missing_minion_targets(e, u):
                features[1] = float(not _other_cast_payoff(actor, e, m, flash))
            elif _temporary_bp_only(u.card):
                features[2] = float(_unspent_reduction(actor, e, m, flash))
        data.append(features)
    return data


class WithContext(dict):
    """Keep the extra context separate from the original 192 hashed features."""


class TraceActor(ValuePolicy):
    """General High policy, also the base for the EX03 specialist."""

    verify_zero_by_default = False

    def __init__(self, weights, seed, options, trace):
        super().__init__(weights, seed)
        self.configure(options)
        self.action_w = tuple(trace["actions"])
        self.target_w = tuple(trace["targets"])
        self.flash_rescue = None
        self.combo = None
        self.combo_turn = None
        self.combo_pending = ()
        self.combo_targets = ()
        self.combo_probe = None

    def choose(self, engine):
        preferred = super().choose(engine)
        if self.combo is None or self.auxiliary or engine.state.step is not Step.MAIN:
            return preferred
        return combo.decide(self, engine, engine.legal_actions(), preferred)

    def _choose(self, e, legal):
        move = super()._choose(e, legal)
        if self.auxiliary or e.state.step is not Step.MAIN:
            return move
        # Controlled prefix replays keep the old policy outside their one
        # assigned intervention. The EX03 actor already checked zero-DP hits.
        full = self.combo is not None and not self.combo.once
        if full and move.kind == "play_card":
            source = e._find(e.state.active.hand, move.payload["iid"])
            if _temporary_bp_only(source.card) and _unspent_reduction(
                self, e, move, False, verify_follow=True
            ):
                keep = [a for a in legal if a != move]
                if keep:
                    legal = keep
                    move = super()._choose(e, legal)
        # The combat planner can replace the learned recommendation with an
        # attack that queues a listener but fails its actual condition. Resolve
        # each such declaration on the masked clone before committing to it.
        if move.kind == "attack" and (full or self.verify_zero_by_default):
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

    def _prevents_lethal(self, e, action, attacker):
        # Start before payment on a masked copy. The engine supplies the actual
        # legal targets, including cost limits, immunities and custom callbacks.
        sim = combo.clone(e)
        defender = sim.state.players[self.seat]
        proxy = deepcopy(self)
        proxy.flash_rescue = (action.payload["iid"], attacker.iid)
        sim._policies[self.seat] = proxy
        try:
            sim.apply_flash_action(defender, action)
        except GameOver as end:
            return end.winner is defender
        return _lethal_attacker(sim, self.seat) is None

    def choose_flash(self, e, legal):
        self.flash_rescue = None
        preferred = super().choose_flash(e, legal)
        if self.auxiliary or len(legal) < 2:
            return preferred
        attacker = _lethal_attacker(e, self.seat)
        if attacker is None:
            return preferred
        # Keep the model's first choice when it saves us. Passing or spending
        # the last Mana on a different threat cannot outrank a proven answer.
        for action in sorted(legal, key=lambda a: a != preferred):
            if action.kind not in ("play_card", "activate_flash_ability"):
                continue
            if self._prevents_lethal(e, action, attacker):
                self.flash_rescue = (action.payload["iid"], attacker.iid)
                return action
        return preferred

    def _actions(self, e, legal):
        choices = super()._actions(e, legal)
        if getattr(self, "_probing", False) or self.auxiliary or len(choices) < 2:
            return choices
        if not (getattr(e, "_flash_ctx", None) or e.state.step is Step.MAIN):
            return choices
        obs = context(self, e, [m for m, _ in choices])
        out = []
        for (m, fs), row in zip(choices, obs):
            if any(row):
                fs = WithContext(fs)
                fs.adjust = float(np.dot(row, self.action_w))
            out.append((m, fs))
        return out

    def _anchor(self, features):
        prior = super()._anchor(features)
        extra = np.asarray([getattr(f, "adjust", 0.0) for f in features], dtype="f")
        return (prior.astype("f") + extra).astype(np.float16)

    def _rescue_target(self, e, eligible):
        contract = getattr(e, "_effect_target_contract", None)
        if not contract or not isinstance(contract[0], CardInstance):
            return None
        source, effect, _ = contract
        if (
            source.owner is not e.state.players[self.seat]
            or source.card.type is not CardType.MAGIC
            or effect.params.get("target_role") == "beneficial"
        ):
            return None
        attacker = _lethal_attacker(e, self.seat)
        if attacker is None or attacker not in eligible:
            return None
        if self.flash_rescue == (source.iid, attacker.iid):
            return attacker
        # Players may ask only for target advice, before the card leaves hand.
        if source in source.owner.hand and self._prevents_lethal(
            e, Action("play_card", {"iid": source.iid}), attacker
        ):
            return attacker
        return None

    def choose_target(self, e, kind, min_n, max_n, eligible):
        if max_n == 1 and eligible:
            rescue = self._rescue_target(e, eligible)
            if rescue is not None:
                return [rescue]
            planned = combo.choose_target(self, e, kind, min_n, max_n, eligible)
            if planned is not None:
                return [planned]
        if min_n == max_n == 1 and len(eligible) > 1:
            rows = target_features(e, self.seat, kind, eligible)
            if rows is not None:
                values = np.asarray(rows) @ self.target_w
                if np.ptp(values) > 1e-6:
                    eligible = [c for c, v in zip(eligible, values) if v == max(values)]
        return super().choose_target(e, kind, min_n, max_n, eligible)
