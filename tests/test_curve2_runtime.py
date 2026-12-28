import hashlib
import json
import shutil

import pytest

from zz import ai_registry
from zz.ai_league import _policy_from_template, _policy_template_for_kind
from zz.decks import KANATANA_YELLOW_RECIPE
from zz.greedy_ai import GreedyLegalPolicy
from zz.high import HighPolicy
from zz.high.ex03 import EX03Actor
from zz.rl_ai import LinearQModel
from zz.web.session import GameSession


def test_public_high_files_and_difficulty_routes(tmp_path, monkeypatch):
    monkeypatch.delenv("ZENONZARD_DEEP_MODEL_PATH", raising=False)
    assert ai_registry._default_deep_model_path() == ai_registry.PUBLIC_DEEP_MODEL_PATH
    manifest = json.loads((ai_registry.PROJECT_ROOT / "PUBLIC_RELEASE_MANIFEST.json").read_bytes())
    models = {row["role"]: row for row in manifest["runtimeModels"]}
    assert set(models) == {
        "public_deep_fallback", "high_ex03_actor", "high_general_actor",
        "high_position", "high_training_priors", "high_card_features",
        "high_combo_continuation", "high_combo_credit",
        "public_normal_fallback",
    }
    assert ai_registry.PUBLIC_DEEP_MODEL_PATH == ai_registry.PROJECT_ROOT / models["public_deep_fallback"]["path"]
    for row in models.values():
        content = (ai_registry.PROJECT_ROOT / row["path"]).read_bytes()
        assert len(content) == row["bytes"]
        assert hashlib.sha256(content).hexdigest() == row["sha256"].lower()
    assert isinstance(ai_registry.resolve_battle_policy("easy", seed=1).policy, GreedyLegalPolicy)
    assert isinstance(ai_registry.resolve_battle_policy("normal", seed=1).policy.model, LinearQModel)
    default = ai_registry.resolve_battle_policy("deep", seed=1)
    assert default.checkpoint_path == ai_registry.PUBLIC_DEEP_MODEL_PATH
    assert isinstance(default.policy, HighPolicy)
    assert default.policy.combo.value is not None and default.policy.combo.gate is not None
    fallback = ai_registry.resolve_battle_policy(
        "codeman", seed=10, codeman_id="absent", data_root=tmp_path
    )
    assert fallback.fallback_used and isinstance(fallback.policy, HighPolicy)
    assert fallback.checkpoint_path == default.checkpoint_path
    assert fallback.policy.combo.gate == default.policy.combo.gate


def test_damaged_bundle_is_rejected_even_after_loading(tmp_path, monkeypatch):
    bundle = tmp_path / "high"
    shutil.copytree(ai_registry.PUBLIC_DEEP_MODEL_PATH.parent, bundle)
    path = bundle / "policy.json"
    ai_registry.resolve_battle_policy("deep", seed=9, deep_model_path=path)
    for name in ("continuation.npz", "gate.npz"):
        head = bundle / name
        saved = head.read_bytes()
        head.write_bytes(b"broken")
        with pytest.raises(ValueError, match="checksum mismatch: " + name):
            ai_registry.resolve_battle_policy("deep", seed=9, deep_model_path=path)
        head.write_bytes(saved)
    value = (bundle / "value.npz").read_bytes()
    (bundle / "value.npz").write_bytes(b"broken")
    with pytest.raises(ValueError, match="checksum mismatch: value.npz"):
        ai_registry.resolve_battle_policy("deep", seed=9, deep_model_path=path)
    monkeypatch.setattr(ai_registry, "PUBLIC_DEEP_MODEL_PATH", path)
    monkeypatch.setattr(ai_registry, "DEFAULT_DEEP_MODEL_PATH", path)
    with pytest.raises(ValueError, match="checksum mismatch: value.npz"):
        ai_registry.resolve_battle_policy("codeman", seed=9, data_root=tmp_path)
    (bundle / "value.npz").write_bytes(value)
    (bundle / "actor.npz").unlink()
    with pytest.raises(FileNotFoundError):
        ai_registry.resolve_battle_policy("deep", seed=9, deep_model_path=path)


@pytest.mark.parametrize("human_side,seat", [("P1", 1), ("P2", 0)])
def test_live_seat_masks_private_cards_and_restores_on_error(tmp_path, human_side, seat):
    def probe(perturb):
        session = GameSession(
            mode="human-vs-ai",
            seed=365,
            human_side=human_side,
            opponent_ai_difficulty="deep",
            ai_data_root=tmp_path,
        )
        engine = session.engine
        me, them = engine.state.players[seat], engine.state.players[1 - seat]
        policy = engine.policy_for(me)
        assert isinstance(policy, HighPolicy) and policy.seat == seat
        if perturb:
            me.deck.reverse()
            them.hand[0], them.deck[0] = them.deck[0], them.hand[0]
            engine.rng.random()
        original = me.deck, them.deck, them.hand, engine.rng, engine._policies
        rng_state = engine.rng.getstate()
        with pytest.raises(RuntimeError, match="interrupted"), policy.view(engine, "choose_flash"):
            sample = [[c.card.id for c in zone] for zone in (me.deck, them.deck, them.hand)]
            assert all(c.iid < 0 for c in (*me.deck, *them.deck, *them.hand))
            assert engine.rng is not original[3]
            raise RuntimeError("interrupted")
        assert all(
            a is b
            for a, b in zip(original, (me.deck, them.deck, them.hand, engine.rng, engine._policies))
        )
        assert engine.rng.getstate() == rng_state
        return sample

    assert probe(False) == probe(True)


def test_league_templates_keep_lookahead_and_independent_seeds(tmp_path):
    template = _policy_template_for_kind(
        "deep",
        seed=4,
        normal_model_path=None,
        deep_model_path=None,
        data_root=tmp_path,
    )
    a, b = (_policy_from_template(template, seed) for seed in (1, 2))
    assert isinstance(a, HighPolicy) and isinstance(b, HighPolicy)
    assert a.policy.rng.getstate() != b.policy.rng.getstate()
    assert not a.policy.auxiliary and not b.policy.auxiliary
    assert a.policy.weights is b.policy.weights
    assert a.policy.combo.gate is not None and a.policy.combo.gate == b.policy.combo.gate


def test_duel_completes_with_two_new_deep_policies(tmp_path):
    session = GameSession(seed=37, mode="ai-vs-ai", ai_data_root=tmp_path)
    left, right = session.ai_policies
    assert left.history is right.history
    assert [left.seat, right.seat] == [0, 1]
    for _ in range(2400):
        if session._game_over:
            break
        session.auto_step(1)
    assert session._game_over
    assert sum(p.policy.stats["compare"] for p in (left, right)) > 0


def test_advice_uses_high_on_the_human_seat_and_only_offers_live_options(tmp_path):
    from zz.web.debug_tools import setup_debug_fixed_board, setup_debug_lab

    session = GameSession(seed=9123, mode="debug-card-lab", ai_data_root=tmp_path)
    setup_debug_lab(session, "yellow_07_02_02c_00", zone="field", compact_board=True,
                    player_forces=[], opponent_forces=[])
    engine = session.engine
    player, opponent = engine.state.players
    player.field[0].summoning_sickness = False
    opponent.life = 1
    setup_debug_fixed_board(session, preserve_board=True)
    before = (engine.rng.getstate(), list(player.deck), list(opponent.hand), list(engine._policies))

    attack = session.advice()
    policy = session._advice_policy_for_player(player)
    assert isinstance(policy, HighPolicy) and policy.seat == 0
    assert attack == session.advice()
    assert session.state_dto()["prompt"]["playerSide"] == attack["playerSide"] == "P1"
    assert session._options[attack["optionId"]].kind == "attack"
    assert before == (engine.rng.getstate(), list(player.deck), list(opponent.hand), list(engine._policies))

    session.choose(attack["promptId"], attack["optionId"])
    target = session.advice()
    assert target["promptId"] != attack["promptId"]
    assert target["kind"] == "attack_target" and target["playerSide"] == session.prompt["playerSide"]
    assert session._options[target["optionId"]].ref is opponent


def test_advice_uses_human_deck_as_p2_even_with_easy_opponent(tmp_path):
    session = GameSession(seed=365, human_side="P2", opponent_ai_difficulty="easy",
                          player_profile={"codemanId": "codeman_09_charlotte_seems"}, ai_data_root=tmp_path)
    advice = session.advice()
    policy = session._advice_policy_for_player(session.human)
    assert isinstance(policy, HighPolicy) and policy.seat == 1
    assert policy.recipe == session._starting_decks[1][0]
    assert advice["playerSide"] == "P2" and advice["optionId"] in session._options
    assert set(advice.get("redrawIids", [])) <= {card.iid for card in session.human.hand}


def _ex03_recipe():
    recipe = dict(KANATANA_YELLOW_RECIPE)
    recipe["yellow_00_01_00_00"] -= 1
    recipe["yellow_00_00_EX03_00"] = 1
    return recipe


@pytest.mark.parametrize("side,seat", [("P1", 0), ("P2", 1)])
def test_high_and_advisor_use_the_same_actor_for_the_same_starting_list(tmp_path, side, seat):
    recipe = _ex03_recipe()
    session = GameSession(
        seed=365, human_side=side, player_recipe=recipe, opponent_ai_difficulty="easy", ai_data_root=tmp_path
    )
    advice = session.advice()
    advisor = session._advice_policy_for_player(session.human)
    high = ai_registry.resolve_battle_policy("deep", seed=session.seed + 1 + seat).policy
    high.bind_deck(seat, *session._starting_decks[seat])
    assert isinstance(advisor.policy, EX03Actor)
    assert type(advisor.policy) is type(high.policy)
    assert advisor.policy is not high.policy and advisor.policy.weights is high.policy.weights
    assert advisor.policy.combo.gate == high.policy.combo.gate
    assert advisor.policy.combo.value is not None and high.policy.combo.value is not None
    assert advice["difficulty"] == "deep" and advice["playerSide"] == side
    assert advice.get("redrawIids", []) == [c.iid for c in high.choose_mulligan(session.engine, session.human)]


@pytest.mark.parametrize("later", ["yellow_03_01_EX04_00", "yellow_03_01_EX04c_00"])
def test_high_routes_by_own_recipe_without_inspecting_the_opponent(tmp_path, later):
    mixed = _ex03_recipe()
    mixed["yellow_03_02_01_01"] -= 1
    mixed[later] = 1
    session = GameSession(
        seed=917, player_recipe=mixed, opponent_recipe=_ex03_recipe(),
        opponent_ai_difficulty="deep", ai_data_root=tmp_path
    )
    opponent = session.engine.policy_for(session.engine.state.players[1])
    advisor = session._advice_policy_for_player(session.human)
    assert isinstance(opponent.policy, EX03Actor)
    assert advisor.mode == "trace"
    assert advisor.policy.weights is not opponent.policy.weights
    assert session.advice()["optionId"] in session._options


def test_advice_follows_the_configured_high_checkpoint(tmp_path, monkeypatch):
    # A change to the single difficulty setting must also reach a new advisor.
    session = GameSession(seed=365, opponent_ai_difficulty="easy", ai_data_root=tmp_path)
    monkeypatch.setattr(ai_registry, "DEFAULT_DEEP_MODEL_PATH", tmp_path / "missing-high.json")
    with pytest.raises(FileNotFoundError, match="missing-high.json"):
        session.advice()
