import hashlib
import json
import shutil

import pytest

from zz import ai_registry
from zz.ai_league import _policy_from_template, _policy_template_for_kind
from zz.curve2 import Curve2Policy
from zz.greedy_ai import GreedyLegalPolicy
from zz.rl_ai import LinearQModel
from zz.web.session import GameSession


def test_public_curve2_files_and_difficulty_routes(tmp_path, monkeypatch):
    monkeypatch.delenv("ZENONZARD_DEEP_MODEL_PATH", raising=False)
    assert ai_registry._default_deep_model_path() == ai_registry.CURVE2_MODEL_PATH
    manifest = json.loads((ai_registry.PROJECT_ROOT / "PUBLIC_RELEASE_MANIFEST.json").read_bytes())
    models = {row["role"]: row for row in manifest["runtimeModels"]}
    for role in ("public_deep_fallback", "curve2_actor", "curve2_position", "curve2_training_priors"):
        row = models[role]
        content = (ai_registry.PROJECT_ROOT / row["path"]).read_bytes()
        assert len(content) == row["bytes"]
        assert hashlib.sha256(content).hexdigest() == row["sha256"].lower()
    assert isinstance(ai_registry.resolve_battle_policy("easy", seed=1).policy, GreedyLegalPolicy)
    assert isinstance(ai_registry.resolve_battle_policy("normal", seed=1).policy.model, LinearQModel)
    default = ai_registry.resolve_battle_policy("deep", seed=1)
    assert default.checkpoint_path == ai_registry.CURVE2_MODEL_PATH
    assert isinstance(default.policy, Curve2Policy)
    fallback = ai_registry.resolve_battle_policy(
        "codeman", seed=10, codeman_id="absent", data_root=tmp_path
    )
    assert fallback.fallback_used and isinstance(fallback.policy, Curve2Policy)


def test_damaged_bundle_is_rejected_even_after_loading(tmp_path):
    bundle = tmp_path / "curve2"
    shutil.copytree(ai_registry.CURVE2_MODEL_PATH.parent, bundle)
    path = bundle / "policy.json"
    ai_registry.resolve_battle_policy("deep", seed=9, deep_model_path=path)
    (bundle / "value.npz").write_bytes(b"broken")
    with pytest.raises(ValueError, match="checksum mismatch: value.npz"):
        ai_registry.resolve_battle_policy("deep", seed=9, deep_model_path=path)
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
        assert isinstance(policy, Curve2Policy) and policy.seat == seat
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
    assert isinstance(a, Curve2Policy) and isinstance(b, Curve2Policy)
    assert a.policy.rng.getstate() != b.policy.rng.getstate()
    assert not a.policy.auxiliary and not b.policy.auxiliary
    assert a.policy.weights is b.policy.weights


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
