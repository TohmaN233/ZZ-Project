"""Bounded Main-step sequence search. Call only inside VisibleSeatPolicy.view.

The simulator never asks the sampled opponent to pass or decline a block.
An unguarded finish stops at any legal blocker. Discount setups can model a
safe block, but cannot claim lethal from it. A changed board invalidates
the continuation, which contains IDs and visible facts only.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Callable

from zz.curve2.combat import FACE, _face_damage, exchange
from zz.curve2.tactics import _missing_minion_targets, _temporary_bp_only
from zz.effects import EffectTiming
from zz.engine import GameOver
from zz.enums import AreaType, AttackTargetKind, CardType, Step
from zz.model import CardInstance

from .combo_value import logit


@dataclass(frozen=True)
class Search:
    """The caller chooses the trained continuation head and the acceptance margin."""

    value: tuple | None = None
    margin: float = 0.0
    gate: tuple | None = None
    threshold: float = 0.0
    once: bool = False
    prefix: int | None = None
    observe: Callable | None = None


@dataclass(frozen=True)
class Move:
    before: tuple
    action: object
    targets: tuple
    destination: int = FACE
    modeled_block: bool = False


@dataclass(frozen=True)
class Line:
    reason: str
    moves: tuple
    gain: float
    win: bool
    affected: tuple = ()


def credit_features(e, line, preferred):
    """Only information available at the decision, including the proposed sequence."""
    p, q = e.state.active, e.state.opponent
    first, last = line.moves[0].action, line.moves[-1].action
    guards = sum(not u.rested for u in q.field)
    pressure = sum(e.effective_dp(u) for u in q.field)
    return tuple(map(float, (
        min(line.gain, 2.0), first == preferred, preferred.kind == "end_turn",
        preferred.kind == "attack", first.kind == "attack", first.kind == "move_card",
        first.kind == "bless", last.kind == "attack", any(m.targets for m in line.moves),
        min(e.state.turn, 12) / 12, len(p.field) / 5, len(q.field) / 5,
        guards / 5, sum(not u.rested for u in p.base) / 7,
        min(p.life, 8) / 8, min(q.life, 8) / 8, min(len(p.hand), 8) / 8,
        min(len(p.deck), 30) / 30, min(len(q.deck), 30) / 30,
        pressure >= p.life, p.life <= 2, q.life <= 2,
        *(line.reason == r for r in ("open", "repeat", "resource", "combine", "unlock", "attach")),
    )))


def clone(engine):
    """Engine damage prevention and healing restrictions are keyed by Python identity."""
    sim = engine.clone_for_simulation()
    for old, new in zip(engine.state.players, sim.state.players):
        for a, b, prefix in [(old, new, "_player"), *((f, g, "_force") for f, g in zip(old.forces, new.forces))]:
            table = getattr(sim, prefix + "_damage_reduction")
            if id(a) in table:
                table[id(b)] = table.pop(id(a))
            for suffix in ("_healing_blocked", "_damage_reduction_blocked"):
                blocked = getattr(sim, prefix + suffix)
                if id(a) in blocked:
                    blocked.remove(id(a))
                    blocked.add(id(b))
    return sim


def _state(e):
    def unit(c):
        return (c.iid, c.card.id, c.rested, e.effective_bp(c), e.effective_dp(c),
                tuple(b.iid for b in c.blessings), frozenset(c.flags), tuple(c.keywords))

    def side(p):
        return (p.life, len(p.deck), len(p.hand), p.movement_right_count, frozenset(p.flags),
                e._player_damage_reduction.get(id(p), 0), id(p) in e._player_damage_reduction_blocked,
                p.side.name in e._next_player_life_damage_prevention,
                tuple((f.force.id, f.life, f.destroyed) for f in p.forces),
                tuple(map(unit, p.field)),
                tuple((c.iid, c.card.id, c.rested, e._mana_color_of(c), frozenset(c.flags)) for c in p.base),
                tuple(c.iid for c in p.trash), tuple(c.iid for c in p.removed))

    active = e.state.active
    return (e.state.turn, e.state.active_idx, side(active), side(e.state.opponent),
            tuple((c.iid, c.card.id, frozenset(c.flags)) for c in active.hand))


def _selection(e, kind, maximum, eligible):
    if maximum != 1 or not eligible or kind not in (
        "enemy_minion", "ally_minion", "ally_base", "any_minion", "hand_base_minion"
    ):
        return None
    contract = getattr(e, "_effect_target_contract", None)
    source = (getattr(e, "_target_selection_context", None) or {}).get("source")
    if source is None and contract:
        source = contract[0]
    if not isinstance(source, CardInstance) or source.owner is not e.state.active:
        return None
    if kind == "any_minion" and not (contract and contract[1].template_id == "refresh_targets"):
        return None
    if kind == "hand_base_minion":
        if not (contract and contract[1].params.get("puts_targets_on_base")
                and all(c in e.state.active.hand for c in eligible)):
            return None
        areas = (AreaType.HAND,)
    else:
        areas = (AreaType.FIELD, AreaType.BASE)
    if not all(isinstance(c, CardInstance) and c.area in areas
               and c.iid > 0 for c in eligible):
        return None
    return (e.state.turn, source.iid, source.card.id, kind, tuple(sorted(c.iid for c in eligible)))


def _morph_attack(actor, e, eligible):
    """Only the actual search prompt exposes these copies. No guessed draw order."""
    contract = getattr(e, "_effect_target_contract", None)
    if (not contract or not contract[1].params.get("morph_from_deck")
            or e.state.active_idx != actor.seat or e.state.step is not Step.MAIN
            or e.state.opponent.side.name in e._next_player_life_damage_prevention):
        return None
    source = (getattr(e, "_target_selection_context", None) or {}).get("source") or contract[0]
    if source not in e.state.active.field or not source.rested:
        return None
    tried = set()
    for card in eligible:
        if (card.area is not AreaType.DECK or card.owner is not e.state.active or card.iid < 0
                or card.card.id in tried or not any(f.timing is EffectTiming.ON_MORPH for f in card.card.effects)):
            continue
        tried.add(card.card.id)
        sim = clone(e)
        active = sim.state.active
        src = sim._find(active.field, source.iid)
        dst = sim._find(active.deck, card.iid)
        sim._policies[actor.seat] = deepcopy(actor)
        try:
            morphed = sim.morph_from_deck(src, chosen=dst)
            # Inside the real target prompt the source callback is still open.
            sim.triggers.resolve_all()
        except GameOver as end:
            if end.winner is active:
                return card
            continue
        if (morphed not in active.field or _damage(sim, morphed) < sim.state.opponent.life):
            continue
        attack = next((m for m in sim.legal_actions()
                       if m.kind == "attack" and _iid(m) == dst.iid), None)
        if attack:
            actor.combo_pending = (Move(_state(sim), attack, ()),)
            actor.stats["combo_morph"] += 1
            return card
    return None


def choose_target(actor, e, kind, minimum, maximum, eligible):
    """Bind a simulated choice to its actual source, window and legal candidate set."""
    if (actor.combo is not None and not actor.auxiliary and not actor.combo.once
            and kind == "deck_field_minion" and maximum == 1):
        return _morph_attack(actor, e, eligible)
    if not actor.combo_targets and actor.combo_probe is None:
        return None
    key = _selection(e, kind, maximum, eligible)
    if not key:
        return None
    if actor.combo_probe is not None:
        if minimum == len(eligible):
            return None
        probe = actor.combo_probe
        pool = eligible if kind != "any_minion" else [c for c in eligible if c.owner is e.state.active and c.rested]
        if not pool:
            return None
        options = sorted(pool, key=lambda c: (not c.rested, e.effective_dp(c), e.effective_bp(c)),
                         reverse=kind != "ally_base")
        if kind == "hand_base_minion":
            options.sort(key=lambda c: any(f.timing is EffectTiming.ON_PLACE_BASE
                                           and f.params.get("obtained_from_outside")
                                           for f in c.card.effects), reverse=True)
        index = int(probe.alternate and not probe.targets and len(options) > 1)
        selected = options[index]
        probe.targets.append((key, selected.iid))
        return selected
    if actor.combo_targets[0][0] == key:
        _, iid = actor.combo_targets[0]
        actor.combo_targets = actor.combo_targets[1:]
        return next(c for c in eligible if c.iid == iid)
    return None


class Probe:
    def __init__(self, alternate):
        self.targets = []
        self.alternate = alternate


def _iid(a):
    return a.payload.get("iid", a.payload.get("attacker_iid"))


def _face(e, unit):
    return next((t for t in e.legal_attack_targets(unit) if t.kind is AttackTargetKind.PLAYER), None)


def _damage(e, unit):
    if e.effective_dp(unit) <= 0 or _face(e, unit) is None or e.legal_blockers(unit):
        return 0
    return _face_damage(e, e.state.opponent, unit, e.effective_dp(unit))


def _apply(actor, e, a, before, alternate=False, *, cost_setup=False):
    """Resolve all automatic effects and explicit target choices on a masked board."""
    sim = clone(e)
    proxy = deepcopy(actor)
    proxy.combo_targets = ()
    proxy.combo_probe = probe = Probe(alternate)
    sim._policies[actor.seat] = proxy
    win = False
    destination = FACE
    blocker = None
    try:
        if a.kind == "attack":
            attacker = sim._find(sim.state.active.field, _iid(a))
            target = _face(sim, attacker)
            if target is None and cost_setup:
                legal = sim.legal_attack_targets(attacker)
                if legal:
                    target = proxy.choose_attack_target(sim, attacker, legal)
                    destination = sim.state.opponent.forces.index(target.ref)
            if target is None or sim.effective_dp(attacker) <= 0:
                return None
            sim.declare_attack(attacker, target)
            # This is one masked response, never evidence that all Flash
            # replies fail. Only the observed game can confirm the result.
            sim.run_flash(triggered_by=("attack", attacker, target))
            live = sim.latest_morph_successor(attacker)
            if live not in sim.state.active.field:
                return None
            guards = sim.legal_blockers(live)
            if guards:
                if not cost_setup:
                    return None
                outcomes = [(b, exchange(sim, live, b)) for b in sim.required_blockers(live, guards) or guards]
                if any(t.loses_attacker for _, t in outcomes):
                    return None
                blocker = max(outcomes, key=lambda x: x[1].cost)[0]
            sim.resolve_attack_after_flash(attacker, target, blocker)
            if blocker is not None and live not in sim.state.active.field:
                return None
        else:
            sim.apply(a)
    except GameOver as end:
        if end.winner is not sim.state.players[actor.seat]:
            return None
        win = True
    if not win and (sim.state.active_idx != actor.seat or sim.state.step is not Step.MAIN):
        return None
    return sim, Move(before, a, tuple(probe.targets), destination, blocker is not None), win


def _units(e):
    p = e.state.active
    return {c.iid: c for c in (*p.hand, *p.field, *p.base)}


def _trigger(unit):
    return any(f.timing is EffectTiming.ON_ATTACK for f in unit.card.effects)


def _replacement_score(e, cards, action):
    replaced = action.payload.get("replace_field_iid", action.payload.get("replace_base_iid"))
    if not replaced:
        return 0
    victim = cards[replaced]
    return -int(not victim.rested) - e.effective_dp(victim) - e.effective_bp(victim) / 500


def _openers(e, legal, preferred, cards, value):
    own, foe = e.state.active, e.state.opponent
    casts = {_iid(a) for a in legal if a.kind == "play_card"}
    locked = any(c.iid not in casts and c.card.type is not CardType.B_MINION for c in own.hand)
    attacks = [a for a in legal if a.kind == "attack"]
    if not value and not attacks and not own.field and foe.life > 3:
        return []
    possible = {}
    for a in legal:
        if a.kind not in ("attack", "play_card", "move_card", "bless"):
            continue
        u = cards[_iid(a)]
        if a.kind == "attack":
            if not _trigger(u) or not (_damage(e, u) or (value and locked and u.card.cost_aura)):
                continue
        elif a.kind == "move_card":
            if a.payload["direction"] == "field_to_base" and not locked:
                continue
            if not value and not locked and not attacks:
                continue
        elif a.kind == "play_card":
            if u.card.type is CardType.MAGIC and _missing_minion_targets(e, u):
                continue
        key = a.kind, u.card.id, u.rested, a.payload.get("direction"), a.payload.get("target_iid")
        rank = (a == preferred, a.kind == "attack", a.kind == "play_card",
                a.kind == "bless", -e.effective_dp(u) if a.kind == "move_card" else e.effective_dp(u),
                _replacement_score(e, cards, a))
        if key not in possible or possible[key][0] < rank:
            possible[key] = rank, a
    return [a for _, a in sorted(possible.values(), key=lambda x: x[0], reverse=True)[:4]]


def _follow(e, after, first, cards, initially, hits):
    """Propose only actions where setup changed cost, combat, targets, or a host."""
    own, foe = after.state.active, after.state.opponent
    active = _units(after)
    first_id = _iid(first)
    initial_foe = {c.iid: e.effective_bp(c) for c in e.state.opponent.field}
    weakened = {c.iid for c in foe.field if after.effective_bp(c) < initial_foe.get(c.iid, 0)}
    base_changed = {u.iid for u in own.base} != {u.iid for u in e.state.active.base}
    generated = {ev["card"].iid for ev in after.zone_move_events
                 if ev["from"] is AreaType.OUTSIDE and ev["to"] is AreaType.HAND}
    results = {}
    for b in after.legal_actions():
        iid = _iid(b)
        if iid is None or iid <= 0:
            continue
        u = active[iid]
        reason = None
        if b.kind == "attack":
            damage = _damage(after, u)
            if not damage:
                continue
            if first.kind == "attack" and first_id == iid:
                reason = "repeat"
            elif damage > hits.get(iid, 0):
                reason = "open"
            elif base_changed and _trigger(u):
                reason = "resource"
        elif b.kind == "play_card" and (iid in cards or iid in generated):
            if u.card.type is CardType.MAGIC and _missing_minion_targets(after, u):
                continue
            if iid not in initially:
                reason = "unlock"
            elif weakened and any(
                f.params.get("bp_delta", 0) < 0 or "max_bp" in f.params for f in u.card.effects
            ):
                reason = "combine"
        elif b.kind == "bless" and first.kind == "play_card" and b.payload["target_iid"] == first_id:
            reason = "attach"
        elif (b.kind == "move_card" and b.payload["direction"] == "base_to_field"
              and not e.state.active.movement_right_count and own.movement_right_count > 0
              and iid in cards and not u.rested):
            reason = "unlock"
        if reason:
            score = (b.kind == "attack", reason == "resource", sum(u.card.cost.values()), after.effective_dp(u),
                     _replacement_score(after, active, b))
            key = (reason, b.kind, u.card.id, b.payload.get("target_iid"))
            if key not in results or score > results[key][0]:
                results[key] = score, b, reason, weakened
    return sorted(results.values(), key=lambda x: x[0], reverse=True)[:3]


def _finish(actor, e, root_hits, actions, moves):
    # A third attack must actually have been opened, strengthened or refreshed.
    for c in sorted(e.state.active.field, key=e.effective_dp, reverse=True):
        if c.iid <= 0:
            continue
        damage = _damage(e, c)
        if (damage < e.state.opponent.life or damage <= 0
                or (damage <= root_hits.get(c.iid, 0) and c.iid not in actions)):
            continue
        a = next((a for a in e.legal_actions() if a.kind == "attack" and _iid(a) == c.iid), None)
        if a is not None:
            out = _apply(actor, e, a, _state(e))
            if out and out[2]:
                return moves + (out[1],)
    return None


def _find(actor, e, legal, preferred, config):
    cards = _units(e)
    initial = {_iid(a) for a in legal if a.kind == "play_card"}
    hits = {u.iid: _damage(e, u) for u in e.state.active.field}
    hp = e.state.opponent.life
    possible = _openers(e, legal, preferred, cards, config.value is not None)
    if not possible:
        return None
    start = _state(e)
    direct = [a for a in legal if a.kind == "attack" and hits.get(_iid(a), 0) >= hp]
    for attack in direct:
        out = _apply(actor, e, attack, start)
        if out and out[2]:
            return Line("direct", (out[1],), 0.0, True)
    if (sum(hits.values()) >= hp and preferred.kind == "attack"
            and hits.get(_iid(preferred), 0) and actor.intent == (e.state.turn, _iid(preferred), FACE)
            and e.state.opponent.side.name not in e._next_player_life_damage_prevention):
        return None
    net = config.value
    best = None
    baseline = logit(e, net) if net else 0
    options = []
    for a in possible:
        cost_setup = bool(net and a.kind == "attack" and cards[_iid(a)].card.cost_aura)
        result = _apply(actor, e, a, start, cost_setup=cost_setup)
        if not result:
            continue
        variants = [result]
        if result[1].targets and len(result[1].targets[0][0][-1]) > 1:
            other = _apply(actor, e, a, start, True, cost_setup=cost_setup)
            if other:
                variants.append(other)
        for mid, first, won in variants:
            if won and first.modeled_block:
                continue
            if won:
                return Line("direct", (first,), 0.0, True)
            roots = _follow(e, mid, a, cards, initial, hits)
            if net and a == preferred:
                baseline = max(baseline, logit(mid, net))
            if not roots:
                continue
            stamp = _state(mid)
            for _, b, reason, weakened in roots:
                if first.modeled_block and reason != "unlock":
                    continue
                out = _apply(actor, mid, b, stamp)
                if not out:
                    continue
                last, second, win = out
                pair = (first, second)
                affected = ()
                if reason == "combine":
                    removed = weakened.difference(c.iid for c in last.state.opponent.field)
                    if not removed:
                        continue
                    # The opener can fill the last slot. Reuse the same card,
                    # not a replacement choice that only exists after setup.
                    solo = [m for m in legal if m.kind == b.kind and _iid(m) == _iid(b)]
                    if not solo or any(
                        alone and (alone[2] or removed.isdisjoint(c.iid for c in alone[0].state.opponent.field))
                        for alone in (_apply(actor, e, m, start) for m in solo)
                    ):
                        continue
                    affected = tuple(sorted(removed))
                if reason == "resource":
                    added = {c.iid for c in mid.state.active.base} - {c.iid for c in e.state.active.base}
                    consumed = added.difference(c.iid for c in last.state.active.base)
                    refreshed = any(c.iid == _iid(b) and not c.rested for c in last.state.active.field)
                    if not (consumed and refreshed and b in legal):
                        continue
                    alone = _apply(actor, e, b, start)
                    if alone and (alone[2] or any(c.iid == _iid(b) and not c.rested
                                               for c in alone[0].state.active.field)):
                        continue
                    affected = tuple(sorted(consumed))
                if win and first.modeled_block:
                    continue
                if not win and not first.modeled_block:
                    swung = {_iid(m.action) for m in pair if m.action.kind == "attack"}
                    triple = _finish(actor, last, hits, swung, pair)
                    if triple:
                        pair, win = triple, True
                if win:
                    line = Line(reason, pair, 0.0, True, affected)
                    if len(pair) == 2:
                        return line
                    best = line
                elif net is not None and not best:
                    if any(c.iid < 0 for c in last.state.active.hand):
                        continue
                    if a.kind == "play_card" and _temporary_bp_only(cards[_iid(a)].card) and reason != "combine":
                        continue
                    if reason == "unlock" and _units(mid)[_iid(b)].card.type is CardType.MAGIC:
                        continue
                    options.append((logit(last, net), reason, pair, affected))
    if best:
        return best
    if options:
        score, reason, pair, affected = max(options, key=lambda x: x[0])
        if score - baseline >= config.margin:
            return Line(reason, pair, score - baseline, False, affected)
    return None


def _execute(actor, e, move):
    a = move.action
    actor.combo_targets = move.targets
    actor.intent = (e.state.turn, _iid(a), move.destination) if a.kind == "attack" else None
    return a


def decide(actor, e, legal, preferred):
    """Continue only an unchanged, legal line. Discard the suffix on any divergence."""
    config = actor.combo
    actor.combo_targets = ()
    if actor.combo_pending:
        move, *tail = actor.combo_pending
        actor.combo_pending = ()
        if move.before == _state(e) and move.action in legal:
            actor.combo_pending = tuple(tail)
            actor.stats["combo_follow"] += 1
            return _execute(actor, e, move)
        actor.stats["combo_interrupted"] += 1
    if config.once and actor.stats["combo_started"]:
        return preferred
    if e.state.turn != actor.combo_turn:
        actor.combo_turn = e.state.turn
        actor.combo_windows = 0
    if actor.combo_windows >= 2:
        return preferred
    if not any(m.kind in ("play_card", "move_card", "bless", "attack") for m in legal):
        return preferred
    actor.combo_windows += 1
    line = _find(actor, e, legal, preferred, config)
    if line is None or (len(line.moves) == 1 and line.moves[0].action == preferred
                        and not line.moves[0].targets and preferred.kind != "attack"):
        return preferred
    if config.gate is not None and not line.win:
        features = credit_features(e, line, preferred)
        setup, follow = (bias + sum(a * b for a, b in zip(w, features, strict=True))
                         for w, bias in config.gate)
        # Commit only when the whole line beats both alternatives: original
        # High, and letting High decide again immediately after setup.
        if setup + follow < config.threshold or follow < 0:
            return preferred
    actor.stats["combo_started"] += 1
    actor.stats["combo_" + line.reason] += 1
    actor.combo_pending = line.moves[1:config.prefix]
    if config.observe:
        config.observe(actor, e, line, preferred)
    return _execute(actor, e, line.moves[0])
