from __future__ import annotations

import importlib.util
import json
import shutil
import tarfile
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("zz_release_files", ROOT / "packaging/release_files.py")
assert SPEC is not None and SPEC.loader is not None
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)


@pytest.mark.parametrize("kind", ["linux", "source", "multiplayer"])
def test_current_product_inventory_includes_untracked_pc02r_rules_and_public_sources(kind):
    files = {path.as_posix() for path in release.release_files(ROOT, kind)}
    cards = {path for path in files if path.startswith("zz/pc02r_cards/") and path != "zz/pc02r_cards/__init__.py"}
    assert len(cards) == 106
    pc03_cards = {path for path in files if path.startswith("zz/pc03_cards/") and path != "zz/pc03_cards/__init__.py"}
    assert len(pc03_cards) == 171
    for pack, expected in (("ex03", 61), ("pc04", 193)):
        names = {path for path in files if path.startswith(f"zz/{pack}_cards/")}
        assert len(names) == expected + 1
        assert {f"zz/{pack}.py", f"zz/{pack}_data.tsv"} <= files
    assert "zz/ex03_helpers.py" in files
    assert {"zz/pc02r_data.tsv", "data/card_transformations.tsv", "data/cards_bilingual_v4.tsv",
            "data/official_cardlist.tsv", "zz/multiplayer/compatibility.json", "zz/pc03.py",
            "zz/pc03_data.tsv"} <= files
    assert not any(release.FORBIDDEN_PARTS.intersection(Path(path).parts) for path in files)
    assert "新建 文本文档.txt" not in files
    assert "data/settings/settings.json" not in files
    assert "seiso.toml" not in files
    assert {"docs/DUEL_FX.md", "docs/EX02C_RULES.md", "docs/ZZ_EXPERIENCE.md"}.isdisjoint(files)
    assert {"zz/ex04.py", "zz/ex04_data.tsv", "zz/ex04_helpers.py", "zz/ex04_cards/_shard2_local.py"} <= files
    assert len([path for path in files if path.startswith("zz/ex04_cards/") and "_EX04_" in path]) == 68
    if kind != "multiplayer":
        base = "zz/web/static/duel3d/"
        assert {base + "voice-bank.js", base + "voices.js"} <= files
        assert {name for name in files if name.startswith(base + "voices/") and name.endswith(".mp3")} == {
            path.as_posix() for path in release.duel_voice_files(ROOT)
        }
        models = {Path(name).stem for name in files if name.startswith(base) and name.endswith(".glb")}
        assert len(models) == 86
        assert "data/featured_decks.json" in files
        assert {f"{base}look/{model}.webp" for model in models} <= files
        assert {path for path in files if path.startswith("data/ai_training/")} == {
            path.as_posix() for path in (*release.HIGH_FILES, release.NORMAL_MODEL_RELATIVE)
        }
        assert {"electron/asset-bootstrap.js", "electron/asset-setup.html", "electron/asset-source.json",
                "zz/web/static/duel-layout.js", "image.png", "package-lock.json"} <= files
    else:
        assert not any(path.startswith(("electron/", "docs/assets/", "data/ai_training/", "zz/web/static/")) for path in files)
        assert "zz/ai_registry.py" not in files
    if kind == "source":
        assert "tools/run_semantic_scenario.py" in files
        assert len([path for path in files if path.startswith("tests/semantic_scenarios/ex04/")]) == 136
        assert "tools/card_translation_exchange.py" in files
        assert "ai_training/codeman_training.py" in files
        assert len([path for path in files if path.startswith("tests/semantic_scenarios/pc02r/")]) == 212
        assert len([path for path in files if path.startswith("tests/semantic_scenarios/ex02c/")]) == 141
        assert len([path for path in files if path.startswith("tests/semantic_scenarios/pc03/")]) == 342
        assert {"tests/test_pc03_cards.py", "tests/test_pc03_outside_selection.py", "tests/test_pc03_authoritative_hash.py"} <= files
        assert {"tests/test_field_entry_capacity.py", "tests/test_lahrs_placement.py",
                "tests/test_pc03_live_regressions.py", "tests/test_transform_visuals.py"} <= files
        assert {"tests/test_ex02c_cards.py", "tools/build_ex02c_correspondence.py"} <= files
        assert {
            "tests/test_ex02c_link_activation_combat.py", "tests/test_ex02c_standby_deadline.py",
            "tests/test_oct29_switch_mana.py", "tests/test_oct29_phase_continuation.py",
            "tests/test_effect_resolution_order_oct29.py", "tests/test_frontend_magic_prompt.py",
            "tests/test_frontend_oct29_feedback.py", "tests/test_eugeo_reactive_shield_combat.py",
            "tests/test_web_session_initialization.py",
            "tests/test_enrico_hand_reset.py", "tests/test_frontend_online_recovery.py",
            "tests/test_multiplayer_battle_log.py", "tests/test_sphinx_effect_source.py",
            "tests/electron_reconnect_gateway_harness.js",
        } <= files


def fixture_workspace(tmp_path: Path) -> Path:
    root = tmp_path / "product"
    for relative in release.release_files(ROOT, "source"):
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if relative.as_posix() in {"zz/pc02r.py", "zz/ex02c.py", "zz/pc03.py", "zz/ex03.py", "zz/pc04.py", "zz/ex04_data.tsv", "zz/web/static/duel3d/voice-bank.js"} or relative.as_posix().startswith("zz/web/static/fx/"):
            shutil.copyfile(ROOT / relative, target)
        else:
            target.write_text("fixture", encoding="utf-8")
    return root


def test_inventory_rejects_missing_required_new_product_file(tmp_path):
    root = fixture_workspace(tmp_path)
    (root / "electron/asset-bootstrap.js").unlink()
    with pytest.raises(FileNotFoundError, match="asset-bootstrap"):
        release.release_files(root, "linux")


def test_inventory_does_not_admit_unrelated_files_in_product_directories(tmp_path):
    root = fixture_workspace(tmp_path)
    unrelated = ("data/private.tsv", "electron/probe.js", "zz/probe.py", "tests/test_private_audit.py",
                 "zz/web/static/fx/unselected.efkefc")
    for name in unrelated:
        (root / name).write_text("must not ship", encoding="utf-8")
    files = {path.as_posix() for path in release.release_files(root, "source")}
    assert files.isdisjoint(unrelated)


def test_copy_fails_if_source_changes_during_snapshot(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    (root / "input.py").write_text("before", encoding="utf-8")
    original_copy = shutil.copy2

    def mutate_after_copy(source, target):
        original_copy(source, target)
        source.write_text("after", encoding="utf-8")

    monkeypatch.setattr(release.shutil, "copy2", mutate_after_copy)
    with pytest.raises(RuntimeError, match="input.py"):
        release.copy_release_tree(root, tmp_path / "snapshot", [Path("input.py")])


def test_staging_cleanup_preserves_existing_versions_and_same_version_artifacts(tmp_path):
    (tmp_path / "package.json").write_text('{"version":"0.4.0"}', encoding="utf-8")
    previous = tmp_path / "dist/releases/v0.3.2/prior.zip"
    same = tmp_path / "dist/releases/v0.4.0/Windows.exe"
    for path in (previous, same):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"existing")
    with release.release_staging(tmp_path, "linux") as (staging, output, version):
        assert version == "0.4.0"
        assert staging.resolve().is_relative_to(output.resolve())
        (staging / "owned").write_bytes(b"temporary")
    assert not staging.exists()
    assert previous.read_bytes() == same.read_bytes() == b"existing"


def test_launcher_has_unix_executable_permissions_in_tar():
    info = tarfile.TarInfo("ZZ-Project-v0.4.0/launch-electron.sh")
    assert release.archive_filter(info).mode == 0o755
    assert release.archive_filter(tarfile.TarInfo("ZZ-Project-v0.4.0/README.md")).mode == 0o644


def test_embedded_manifest_excludes_self_referential_artifact_hashes_only(tmp_path):
    artifact_keys = ("windowsInstaller", "linuxBundle", "sourcePackage", "multiplayerServer")
    manifest = {key: {"filename": f"{key}.zip", "bytes": 12, "sha256": "artifact-hash"} for key in artifact_keys}
    manifest["runtimeRootFiles"] = [{"path": "image.png", "bytes": 12, "sha256": "content-hash"}]
    manifest["runtimeModels"] = [{"path": "model.npz", "bytes": 13, "sha256": "model-hash"}]
    path = tmp_path / "PUBLIC_RELEASE_MANIFEST.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    release.prepare_embedded_manifest(tmp_path)
    actual = json.loads(path.read_text(encoding="utf-8"))
    for key in artifact_keys:
        assert actual[key] == {"filename": f"{key}.zip"}
    assert actual["runtimeRootFiles"] == manifest["runtimeRootFiles"]
    assert actual["runtimeModels"] == manifest["runtimeModels"]
    assert actual["artifactIntegrity"]["checksumFile"] == "SHA256SUMS.txt"


@pytest.mark.parametrize("kind", ["linux", "source", "multiplayer"])
def test_guest_outfits_ship_in_clients_only_without_blender_sources(kind):
    files = {path.name for path in release.release_files(ROOT, kind)}
    for model in ("Dans000", "Shin000", "Shin001", "Shin002", "Shin003"):
        assert model + ".blend" not in files
        for suffix in (".glb", ".webp"):
            assert (model + suffix in files) == (kind != "multiplayer")


@pytest.mark.parametrize("kind", ["linux", "source"])
def test_bundled_lobby_models_include_their_wardrobe_images(kind):
    from zz.web.profiles import WARDROBE
    files = {path.as_posix() for path in release.release_files(ROOT, kind)}
    for owner, models in WARDROBE.items():
        for model in models:
            assert f"zz/web/static/duel3d/{model}.glb" in files
            assert f"zz/web/static/duel3d/look/{model}.webp" in files
    for model in ("Kiri000", "Asun000"):
        assert f"zz/web/static/duel3d/{model}.png" in files


def test_featured_decks_are_distinct_legal_copies_of_selected_themes():
    from zz.decks import card_min_environment, validate_forces, validate_user_deck_recipe

    decks = json.loads((ROOT / "data/featured_decks.json").read_bytes())
    leaders = {deck["featuredCardId"] for deck in decks}
    assert len(decks) == len(leaders) == 12
    assert len({deck["id"] for deck in decks}) == len(decks)
    riders = {
        deck["featuredCardId"] for deck in decks
        if any("_EX04" in card for card in deck["recipe"])
    }
    assert riders == {"white_09_01_EX04_00", "blue_07_01_EX04_00"}
    nova_pair = {"red_08_01_04_00", "purple_07_01_04_00"}
    assert sum(nova_pair.issubset(deck["recipe"]) for deck in decks) == 1
    purple = next(deck for deck in decks if deck["featuredCardId"] == "purple_07_01_04_01")
    assert all(card.startswith("purple_") for card in purple["recipe"])
    assert sum("_00_00_03_" in card for card in leaders) == 5
    assert {"white_09_01_EX03_00", "yellow_02_01_EX03_00", "yellow_05_02_02c_00"} <= leaders
    for deck in decks:
        assert deck["name"].strip()
        assert deck["featuredCardId"] in deck["recipe"]
        validate_user_deck_recipe(deck["recipe"])
        validate_forces(deck["forces"])
        assert max(map(card_min_environment, deck["recipe"])) in (2, 3)
