"""Check what a move can accomplish before ranking it in the masked game."""

from __future__ import annotations

from copy import deepcopy

from zz.effects import EffectTiming, effect_target_filter
from zz.engine import GameOver
from zz.enums import AttackTargetKind, CardType, Step
from zz.model import CardInstance


def attack_targets(engine, unit, targets):
    """A zero-DP declaration can still trigger effects or force a battle."""
    if engine.effective_dp(unit) > 0:
        return targets
    blockers = engine.legal_blockers(unit)
    if engine.required_blockers(unit, blockers):
        return targets
    useful = []
    for target in targets:
        # Let the engine check conditions, blessings, other allied listeners
        # and the distinction between attacking a Force and attacking a player.
        sim = engine.clone_for_simulation()
        own = sim.state.active
        attacker = sim._find(own.field, unit.iid)
        destination = next(
            t
            for t in sim.legal_attack_targets(attacker)
            if t.kind is target.kind
            and (t.kind is AttackTargetKind.PLAYER or t.ref.force.id == target.ref.force.id)
        )
        pending = len(sim.triggers._queue)
        sim.declare_attack(attacker, destination, resolve_triggers=False)
        if sim.effective_dp(attacker) > 0 or any(
            item.instance.owner is own for item in list(sim.triggers._queue)[pending:]
        ):
            useful.append(target)
    return useful


def _temporary_bp_only(card):
    if card.type is not CardType.MAGIC:
        return False
    # Vorpal Strike and its reprint use a callback for the variable -300/-600.
    if card.id in {"red_02_03_02c_01", "red_02_03_EX02_01"}:
        return True
    return (
        bool(card.effects)
        and not card.triggers
        and all(
            effect.timing is EffectTiming.ON_CAST_MAGIC
            and effect.template_id in {"stat_modifier", "stat_modifier_all"}
            and effect.target_kind == "enemy_minion"
            and effect.params.get("duration") == "turn"
            and effect.params.get("bp_delta", 0) < 0
            and not effect.params.get("dp_delta")
            and not effect.params.get("keyword")
            for effect in card.effects
        )
    )


def _improved_attacks(engine, blocker, before, after):
    flash = getattr(engine, "_flash_ctx", None)
    current = flash[1] if flash and flash[0] == "attack" else None
    for unit in engine.state.active.field:
        if current is not None and unit is not current:
            continue
        if unit is not current and (
            engine.effective_dp(unit) <= 0 or not engine.legal_attack_targets(unit)
        ):
            continue
        bp = engine.effective_bp(unit)
        if not (after <= bp <= before):
            continue
        blockers = engine.legal_blockers(unit)
        if blocker in (engine.required_blockers(unit, blockers) or blockers):
            yield unit.iid


def bp_target(engine, eligible):
    """Give sequential reductions a common target when needed for a KO."""
    contract = getattr(engine, "_effect_target_contract", None)
    if not contract:
        return None
    source, effect, _ = contract
    if (
        not isinstance(source, CardInstance)
        or source.owner is not engine.state.active
        or not _temporary_bp_only(source.card)
    ):
        return None
    effects = source.card.effects
    if effect not in effects or "bp_delta" not in effect.params:
        return None
    deltas = [
        -engine._effect_modified_bp_delta(e.params["bp_delta"]) for e in effects[effects.index(effect) :]
    ]
    total = sum(deltas)

    def priority(target):
        bp = engine.effective_bp(target)
        if bp <= deltas[0]:
            return 3, bp, engine.effective_dp(target)
        if bp <= total:
            return 2, bp, engine.effective_dp(target)
        if any(_improved_attacks(engine, target, bp, bp - total)):
            return 1, bp, engine.effective_dp(target)
        return 0, 0, 0

    score, best = max(((priority(t), t) for t in eligible), key=lambda pair: pair[0])
    return best if score[0] else None


def _play(engine, action, flash, seat):
    if flash:
        engine.apply_flash_action(engine.state.players[seat], action)
    else:
        engine.apply(action)


def _missing_minion_targets(engine, source):
    """Only screen spells whose cast clauses all depend on field targets."""
    if not source.card.effects or source.card.triggers:
        return False
    for effect in source.card.effects:
        if (
            effect.timing is not EffectTiming.ON_CAST_MAGIC
            or effect.target_kind not in {"enemy_minion", "enemy_minion_cost_at_most_4", "any_minion"}
            or effect.target_kind_resolver
            or effect.pre_target_fn
            or effect.params.get("applies_to_future")
        ):
            return False
        eligible = engine._eligible_targets(
            source.owner,
            effect.target_kind,
            filter_fn=effect_target_filter(engine, effect, source=source),
            source=None if effect.params.get("all_targets") else source,
        )
        # Destroying only our own units needs a separate payoff. A bounce or
        # buff can legitimately target one of our own minions.
        if any(c.owner is not source.owner or effect.template_id != "destroy_targets" for c in eligible):
            return False
    return True


def _board_improved(old, new):
    if new.life > old.life or len(new.field) > len(old.field):
        return True
    if sum(not c.rested for c in new.base) > sum(not c.rested for c in old.base):
        return True
    if any(b.life > a.life or (a.rested and not b.rested) for a, b in zip(old.forces, new.forces)):
        return True
    previous = {c.iid: c for c in old.field}
    for unit in new.field:
        c = previous.get(unit.iid)
        if c is None or (c.rested and not unit.rested) or unit.bp > c.bp or unit.dp > c.dp:
            return True
    return False


def _other_cast_payoff(policy, engine, action, flash):
    """Resolve a questionable cast in the masked view, including listeners and secondary effects."""
    sim = engine.clone_for_simulation()
    seat = policy.seat
    sim._policies[seat] = deepcopy(policy)
    own, rival = sim.state.players[seat], sim.state.players[1 - seat]
    before, enemy = engine.state.players[seat], engine.state.players[1 - seat]
    try:
        _play(sim, action, flash, seat)
    except GameOver as end:
        return end.winner is not None and end.winner.side == own.side

    # Discount the spell itself and its payment. Compare the opponent's
    # board in reverse so an enemy readying on our cast is never a benefit.
    return (
        len(own.hand) >= len(before.hand)
        or len(rival.deck) < len(enemy.deck)
        or len(rival.hand) < len(enemy.hand)
        or _board_improved(before, own)
        or _board_improved(rival, enemy)
    )


def _removed_by(sim, action, reductions, flash, *, undo):
    branch = sim.clone_for_simulation()
    if undo:
        for enemy in branch.state.opponent.field:
            enemy.bp_mod += reductions.get(enemy.iid, 0)
    if action.kind == "attack":
        source = branch._find(branch.state.active.field, action.payload["attacker_iid"])
        targets = branch.legal_attack_targets(source)
        if not targets:
            return set()
        target = branch.policy_for(source.owner).choose_attack_target(branch, source, targets)
        branch.declare_attack(source, target)
    else:
        _play(branch, action, flash, branch.state.active_idx)
    return reductions.keys() - {c.iid for c in branch.state.opponent.field}


def _follow_up_kills(sim, reductions, flash):
    """Try a paid second action, then check it would fail without the first spell."""
    active = sim.state.active
    cards = {c.iid: c for c in (*active.hand, *active.field)}
    moves = sim.legal_flash_actions(active) if flash else sim.legal_actions()
    for action in moves:
        if action.kind not in ("play_card", "attack"):
            continue
        is_attack = action.kind == "attack"
        unit = cards[action.payload["attacker_iid" if is_attack else "iid"]]
        if not _temporary_bp_only(unit.card) and not any(
            (
                effect.timing is EffectTiming.ON_ATTACK
                if is_attack
                else effect.timing in (EffectTiming.ON_SUMMON, EffectTiming.ON_CAST_MAGIC)
            )
            and (effect.params.get("bp_delta", 0) < 0 or "max_bp" in effect.params)
            for effect in unit.card.effects
        ):
            continue

        kills = _removed_by(sim, action, reductions, flash, undo=False)
        if kills and kills - _removed_by(sim, action, reductions, flash, undo=True):
            return True
    return False


def _useful_spell(policy, engine, action, flash):
    # Pay the real cost and resolve each clause in order. This accounts for
    # target protection, aura BP, double casts and area effects.
    sim = engine.clone_for_simulation()
    own, rival = sim.state.active, sim.state.opponent
    sim._policies[policy.seat] = deepcopy(policy)
    before = {c.iid: sim.effective_bp(c) for c in rival.field}
    try:
        _play(sim, action, flash, policy.seat)
        if before.keys() - {c.iid for c in rival.field}:
            return True
        if (
            len(own.hand) >= len(engine.state.active.hand)
            or own.life > engine.state.active.life
            or rival.life < engine.state.opponent.life
        ):
            return True
        reductions = {}
        improved = set()
        for enemy in rival.field:
            now = sim.effective_bp(enemy)
            old = before.get(enemy.iid, now)
            if now < old:
                improved.update(_improved_attacks(sim, enemy, old, now))
                reductions[enemy.iid] = old - now
        if improved:
            # During Flash the attack is already committed. In Main, check that
            # our actor would actually attack instead of spending and passing.
            context = getattr(sim, "_flash_ctx", None)
            if flash and context and context[0] == "attack":
                return True
            if not flash:
                follow = sim.policy_for(own)._choose(sim, sim.legal_actions())
                if follow.kind == "attack" and follow.payload["attacker_iid"] in improved:
                    return True
        return bool(reductions) and _follow_up_kills(sim, reductions, flash)
    except GameOver as end:
        return end.winner is not None and end.winner.side == own.side


def candidates(policy, engine, legal, *, flash=False):
    """Constrain only Curve2's choices. Player and rules-engine legality stays intact."""
    own_turn = engine.state.active_idx == policy.seat
    if len(legal) < 2 or (not flash and (not own_turn or engine.state.step is not Step.MAIN)):
        return legal
    own = engine.state.players[policy.seat]
    hand = {c.iid: c for c in own.hand}
    result = []
    for action in legal:
        if action.kind == "attack":
            unit = engine._find(own.field, action.payload["attacker_iid"])
            if engine.effective_dp(unit) <= 0 and not attack_targets(
                engine, unit, engine.legal_attack_targets(unit)
            ):
                continue
        elif action.kind == "play_card" and hand[action.payload["iid"]].card.type is CardType.MAGIC:
            source = hand[action.payload["iid"]]
            if _missing_minion_targets(engine, source):
                if not _other_cast_payoff(policy, engine, action, flash):
                    continue
            elif (
                own_turn
                and _temporary_bp_only(source.card)
                and not _useful_spell(policy, engine, action, flash)
            ):
                continue
        result.append(action)
    return result
