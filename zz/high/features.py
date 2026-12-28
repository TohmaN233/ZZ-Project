"""Context available to both recorded and live decisions. Never consume opponent hidden zones."""

import numpy as np

POTION = "yellow_02_02_EX03_00"
DRAIN = "purple_03_02_04_00"
BIND = "yellow_08_02_EX03_00"
NAMES = (
    "summon",
    "cheap",
    "big",
    "pressure",
    "magic",
    "flash_off",
    "flash_def",
    "to_base",
    "to_field",
    "blocker",
    "swing",
    "point",
    "finish",
    "outnumber",
    "trade",
    "base",
    "bless",
    "replace",
    "new_body",
    "new_attack",
    "ex03_spell",
    "activate",
    "burst",
    "restore",
    "new_bless",
    "delayed",
    "setup",
    "flood",
    "foreclose",
    "body_early",
    "ability",
    "defend",
    "rin",
    "shield",
    "zero",
    "tempo",
    "step",
)


def action_features(engine, seat, flash, choices, attributes):
    """Build the frozen 37-column input from our hand and the public board."""
    own, foe = engine.state.players[seat], engine.state.players[1 - seat]
    own_turn = engine.state.active_idx == seat
    hand = {unit.iid: unit.card.id for unit in own.hand}
    allies = {unit.iid: unit for unit in own.field}
    dp = {iid: engine.effective_dp(unit) for iid, unit in allies.items()}
    ready_enemy_bp = [engine.effective_bp(unit) for unit in foe.field if not unit.rested]
    attackers = {a.payload["attacker_iid"] for a, _ in choices if a.kind == "attack"}
    pressure = sum(points > 0 and iid in attackers for iid, points in dp.items())
    threatened = sum(engine.effective_dp(unit) > 0 for unit in foe.field) >= sum(
        not unit.rested for unit in own.field
    )
    wheel = any(f.force.id == "force_rin" and not f.destroyed and not f.rested for f in own.forces)
    result = np.zeros((len(choices), len(NAMES)))
    for row, (action, _) in zip(result, choices):
        payload = action.payload
        if action.kind == "play_card":
            key = hand.get(payload["iid"])
            meta = attributes.get(key)
            if not meta:
                continue
            kind, cost, bp, points, on_summon = meta
            if kind == "F_MINION":
                row[0:4] = 1, cost <= 2, min(1.5, cost / 6), min(1.5, points / 2)
                row[17:19] = bool(payload.get("replace_field_iid")), "_EX03_" in key
                row[27] = len(own.field) >= 4
                row[29:32] = engine.state.turn <= 6, bool(on_summon), threatened
                row[35:37] = min(1.5, bp / 650), not own.field
            elif kind == "MAGIC":
                row[4:7] = not flash, flash and own_turn, flash and not own_turn
                row[20:24] = "_EX03_" in key, key == POTION, key == BIND, key == DRAIN
        elif action.kind == "move_card":
            if payload["direction"] == "field_to_base":
                row[7] = 1
                unit = allies.get(payload["iid"])
                if unit is not None:
                    row[9] = not unit.rested and dp[unit.iid] > 0
                    row[25:27] = unit.rested or not dp[unit.iid], len(own.base) <= 4
            else:
                row[8] = 1
                row[26] = len(own.base) <= 4
        elif action.kind == "attack":
            unit = allies.get(payload["attacker_iid"])
            if unit is None:
                continue
            points = dp[unit.iid]
            row[10:13] = 1, min(1.5, max(0, points) / 2), points >= foe.life
            row[13] = pressure > len(ready_enemy_bp)
            row[14] = any(bp > engine.effective_bp(unit) for bp in ready_enemy_bp)
            row[19] = "_EX03_" in unit.card.id
            row[28] = own.life <= 3 or threatened
            row[32:35] = wheel, not ready_enemy_bp, points <= 0
        elif action.kind == "play_to_base":
            row[15] = 1
        elif action.kind == "bless":
            row[16] = 1
            unit = allies.get(payload.get("target_iid"))
            if unit is not None:
                row[24] = "_EX03_" in unit.card.id
    return result
