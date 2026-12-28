"""The policy must score blockers that can actually block this particular attacker."""
import random

import pytest

from zz.engine import Engine
from zz.enums import AreaType, CardType, Color, Keyword, Side, Step
from zz.model import Card, CardInstance, GameState, Player
from zz.rl_ai import FeatureExtractor


def setup_attack():
    player, foe = Player("A", Side.P1), Player("B", Side.P2)
    game = Engine(GameState([player, foe], turn=5, step=Step.MAIN), random.Random(1))

    def minion(owner, name, cost, bp):
        card = Card(name, name, name, CardType.F_MINION, cost={Color.RED: cost}, bp=bp, dp=1)
        unit = CardInstance(card, owner, area=AreaType.FIELD, summoning_sickness=False)
        owner.field.append(unit)
        game.state.present_at_turn_start.add(unit.iid)
        return unit

    attacker = minion(player, "attacker", 2, 400)
    large = minion(foe, "large", 4, 900)
    small = minion(foe, "small", 2, 200)
    return game, attacker, large, small


def action_features(game):
    actions = game.legal_actions()
    [(_, features)] = [
        row for row in FeatureExtractor().features_for_actions(game, game.state.active, actions)
        if row[0].kind == "attack"
    ]
    assert features["attack_has_player_target"] == 1
    return features


@pytest.mark.parametrize("keyword", [Keyword.UNBLOCKABLE, Keyword.SNEAKING])
@pytest.mark.parametrize("bp", [400, 900])
def test_forbidden_blocker_does_not_make_attack_look_suicidal(keyword, bp):
    game, attacker, large, small = setup_attack()
    attacker.extra_keywords.append(keyword)
    large.card.bp = bp
    assert game.legal_blockers(attacker) == ([] if keyword == Keyword.UNBLOCKABLE else [small])
    features = action_features(game)
    assert not features.get("attack_larger_ready_blocker_count")
    assert not features.get("attack_equal_ready_blocker_count")
    assert not features.get("attack_suicide_into_larger_blocker_without_pressure")


def test_equal_legal_blocker_not_replaced_by_illegal_larger_one():
    game, attacker, _, small = setup_attack()
    attacker.extra_keywords.append(Keyword.SNEAKING)
    small.card.bp = attacker.card.bp
    assert game.legal_blockers(attacker) == [small]
    features = action_features(game)
    assert features.get("attack_equal_ready_blocker_count") == pytest.approx(1 / 6)
    assert not features.get("attack_larger_ready_blocker_count")


def test_real_larger_blocker_is_still_scored():
    game, attacker, large, small = setup_attack()
    assert game.legal_blockers(attacker) == [large, small]
    features = action_features(game)
    assert features["attack_larger_ready_blocker_count"] == pytest.approx(1 / 6)
    assert features["attack_suicide_into_larger_blocker_without_pressure"] == 1
