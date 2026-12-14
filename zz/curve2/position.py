"""Visible end-of-turn value inputs. One view per real seat, before End triggers."""

from collections import Counter

from zz.enums import CardType, Color, Keyword
from zz.forces import _force_can_exert

FORCES = (
    "force_rin",
    "force_kai",
    "force_chi",
    "force_so2",
    "force_so",
    "force_e",
    "force_sei",
    "force_kon",
    "force_sho",
    "force_li",
)


def side_features(engine, player, ours):
    active = {f.force.id for f in player.forces if _force_can_exert(f)}
    wheel = "force_rin" in active
    u = player.field
    dps = []
    guards = []
    bps = []
    power = 0.0
    cost = 0.0
    free = 0
    for m in u:
        bp, dp = max(0, engine.effective_bp(m)) / 100, max(0, engine.effective_dp(m))
        bps.append(bp)
        dps.append(dp)
        cost += sum(m.card.cost.values())
        power += dp * (0.5 + bp / 9)
        if engine.has_keyword(m, Keyword.UNBLOCKABLE):
            free += dp
        if not engine.has_keyword(m, Keyword.CANNOT_BLOCK) and (
            not m.rested or not ours or (wheel and not m.card.is_token)
        ):
            guards.append(bp)
    mana = Counter(engine._mana_color_of(x) for x in player.base)
    colored = len(player.base) - mana[Color.COLORLESS]
    ready = sum(not x.rested for x in player.base)
    effective = sorted(dps, reverse=True)
    result = [
        player.life,
        min(player.life, 3),
        len(player.deck),
        min(len(player.deck), 6),
        len(player.hand),
        len(player.base),
        min(6, len(player.base)),
        colored,
        ready if ours else 0,
        len(u),
        cost,
        len(guards),
        sum(guards),
        max(guards, default=0),
        max(bps, default=0),
        sum(bps),
        sum(dps),
        power,
        free,
        max(dps, default=0),
        sum(x > 0 for x in dps),
        sum(x >= 2 for x in dps),
        sum(x >= 5 for x in bps),
        sum(x >= 7 for x in bps),
        sum(f.life for f in player.forces if not f.destroyed),
        *[int(f in active) for f in FORCES],
    ]
    return result, effective, len(guards), "force_kai" in active


def position(engine, seat):
    p, q = engine.state.players[seat], engine.state.players[1 - seat]
    a, ad, ag, ak = side_features(engine, p, True)
    b, bd, bg, bk = side_features(engine, q, False)

    def incoming(dp, g, k, life):
        direct = sum(max(0, x - int(k)) for x in dp[g:])
        return [direct, life - direct, int(life <= direct), int(life - direct <= 1), len(dp) - g]

    mana = Counter(engine._mana_color_of(x) for x in p.base)
    colorfix = any(f.force.id == "force_kon" and _force_can_exert(f) for f in p.forces)
    hand = Counter()
    for x in p.hand:
        c = x.card
        if c.type is CardType.B_MINION:
            hand["base"] += 1
            continue
        cost = sum(c.cost.values())
        if c.type is CardType.MAGIC:
            hand["magic"] += 1
        if not colorfix and any(k != Color.COLORLESS and mana[k] < v for k, v in c.cost.items()):
            hand["screw"] += 1
        if cost <= len(p.base) + 1:
            hand["on_curve"] += 1
            hand["dp"] += c.dp
            hand["bp"] += c.bp / 100
        else:
            hand["expensive"] += 1
    features = [
        engine.state.turn,
        int(p.is_first_player),
        *a,
        *b,
        *[x - y for x, y in zip(a, b)],
        *incoming(ad, bg, bk, q.life),
        *incoming(bd, ag, ak, p.life),
        *[hand[k] for k in ("base", "magic", "screw", "on_curve", "dp", "bp", "expensive")],
    ]
    return features
