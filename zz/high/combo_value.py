"""Value of a Main-step position, from the active player's information set."""

from __future__ import annotations

import numpy as np

from zz.curve2.combat import _face_damage
from zz.curve2.position import position
from zz.enums import AttackTargetKind, CardType, Keyword


def load_value(file):
    with np.load(file, allow_pickle=False) as model:
        mean, scale, weights, bias = (model[k] for k in ("mean", "scale", "weights", "bias"))
    if (mean.shape != (145,) or scale.shape != mean.shape or weights.shape != mean.shape
            or bias.shape != (1,) or not np.isfinite(np.r_[mean, scale, weights, bias]).all()
            or (scale <= 0).any()):
        raise ValueError("Invalid High continuation head")
    for array in (mean, scale, weights):
        array.setflags(write=False)
    return mean, scale, weights, float(bias[0])


def load_gate(file):
    with np.load(file, allow_pickle=False) as model:
        w, bias = model["weights"], model["bias"]
    if (w.shape != (2, 28) or bias.shape != (2,)
            or not np.isfinite(w).all() or not np.isfinite(bias).all()):
        raise ValueError("Invalid High intervention head")
    return tuple((tuple(map(float, row)), float(b)) for row, b in zip(w, bias, strict=True))


def inputs(engine):
    """Same observation on a live turn and after a simulated setup.

    Only hand/deck counts for the opponent. Never use a library's order.
    """
    state = engine.state
    own, foe = state.active, state.opponent
    x = position(engine, state.active_idx)
    hits = []
    free = 0
    for unit in own.field:
        if not any(t.kind is AttackTargetKind.PLAYER for t in engine.legal_attack_targets(unit)):
            continue
        dp = _face_damage(engine, foe, unit, engine.effective_dp(unit))
        if dp > 0:
            hits.append(dp)
            if not engine.legal_blockers(unit):
                free += dp
    guards = sum(not u.rested and not engine.has_keyword(u, Keyword.CANNOT_BLOCK) for u in foe.field)
    pressure = sum(sorted(hits, reverse=True)[guards:])
    x.extend((
        own.movement_right_count, sum(not c.rested for c in foe.base),
        len(hits), sum(hits), max(hits, default=0), free, guards, pressure,
        len(hits) - guards, pressure >= foe.life, free >= foe.life,
        sum(u.rested for u in own.field), sum(u.rested for u in foe.field),
        sum(len(u.blessings) for u in own.field), sum(len(u.blessings) for u in foe.field),
        sum(engine.has_keyword(u, Keyword.FLYING) for u in own.field),
        sum(engine.has_keyword(u, Keyword.FLYING) for u in foe.field),
        sum(c.card.type is CardType.MAGIC and c.card.flash_timing_ok for c in own.hand),
        sum(c.card.type is CardType.F_MINION and sum(c.card.cost.values()) <= 3 for c in own.hand),
        sum(not c.rested and c.card.type is CardType.F_MINION for c in own.base),
        min(own.life, 2) - min(foe.life, 2),
    ))
    return x


def logit(engine, net):
    mean, scale, weights, bias = net
    z = np.clip((np.asarray(inputs(engine)) - mean) / scale, -5, 5)
    return float(z @ weights + bias)
