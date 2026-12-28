"""Preferences learned from recorded actions and targets, evaluated inside the seat mask."""

from __future__ import annotations

from copy import deepcopy

import numpy as np

from zz.curve2.combat import CombatPlanner, exchange
from zz.curve2.endgame import ValuePolicy
from zz.curve2.tactics import (
    _board_improved,
    _missing_minion_targets,
    _other_cast_payoff,
    _temporary_bp_only,
    attack_targets,
)
from zz.engine import GameOver
from zz.enums import CardType, Step
from zz.model import CardInstance
from zz.pc01 import _basic_control_current

NAMES = ("no_damage", "empty_target", "unspent_temporary_bp", "unfavourable_exchange")
TARGETS = ("ally_buff", "removes_attacker", "removes_enemy", "readies_ally", "draw_for_ally")
ZERO = (0.0,) * len(NAMES)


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


def _unspent_reduction(actor, e, action, flash):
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
    return not any(
        m.kind in ("play_card", "attack", "bless")
        or (m.kind == "move_card" and m.payload.get("direction") == "base_to_field")
        for m in sim.legal_actions()
    )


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

    def __init__(self, weights, seed, options, trace):
        super().__init__(weights, seed)
        self.configure(options)
        self.action_w = tuple(trace["actions"])
        self.target_w = tuple(trace["targets"])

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

    def choose_target(self, e, kind, min_n, max_n, eligible):
        if min_n == max_n == 1 and len(eligible) > 1:
            rows = target_features(e, self.seat, kind, eligible)
            if rows is not None:
                values = np.asarray(rows) @ self.target_w
                if np.ptp(values) > 1e-6:
                    eligible = [c for c, v in zip(eligible, values) if v == max(values)]
        return super().choose_target(e, kind, min_n, max_n, eligible)
