from __future__ import annotations

import json
import re
from pathlib import Path

from zz.multiplayer.compatibility import (
    AUTHORITATIVE_DEFINITION_PATHS,
    COMPATIBILITY,
    calculate_card_database_checksum,
)
from zz.multiplayer.match import RULES_VERSION
from zz.multiplayer.protocol import PROTOCOL_VERSION


ROOT = Path(__file__).resolve().parents[1]


def test_static_manifest_matches_versions_and_authoritative_definitions() -> None:
    package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")

    assert COMPATIBILITY["applicationVersion"] == package["version"]
    assert re.search(rf'^version = "{re.escape(package["version"])}"$', pyproject, re.MULTILINE)
    assert COMPATIBILITY["protocolVersion"] == PROTOCOL_VERSION
    assert COMPATIBILITY["rulesVersion"] == RULES_VERSION
    assert COMPATIBILITY["cardDatabaseChecksum"] == calculate_card_database_checksum(ROOT)


def test_checksum_scope_covers_the_authoritative_card_and_rules_sources() -> None:
    required = {
        "data/cards_bilingual_v4.tsv",
        "data/ex02_ex02c_equivalences.tsv",
        "data/ex04_ex04c_equivalences.tsv",
        "zz/basic.py",
        "zz/card_identity.py",
        "zz/deckcode0.py",
        "zz/effects.py",
        "zz/engine.py",
        "zz/ex02.py",
        "zz/ex02c.py",
        "zz/ex02c_data.tsv",
        "zz/forces.py",
        "zz/multiplayer/match.py",
        "zz/pc01.py",
        "zz/pc03.py",
        "zz/pc03_data.tsv",
        "zz/web/session.py",
    }

    assert required <= set(AUTHORITATIVE_DEFINITION_PATHS)
    ex02c_modules = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "zz/ex02c_cards").glob("*.py")
    }
    assert len(ex02c_modules) == 71
    assert ex02c_modules <= set(AUTHORITATIVE_DEFINITION_PATHS)
    pc03_modules = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "zz/pc03_cards").glob("*.py")
    }
    assert len(pc03_modules) == 172
    assert pc03_modules <= set(AUTHORITATIVE_DEFINITION_PATHS)
    for pack, count in (("ex03", 62), ("pc04", 194)):
        modules = {
            path.relative_to(ROOT).as_posix()
            for path in (ROOT / f"zz/{pack}_cards").glob("*.py")
        }
        assert len(modules) == count
        assert modules | {f"zz/{pack}.py", f"zz/{pack}_data.tsv"} <= set(AUTHORITATIVE_DEFINITION_PATHS)
    assert "zz/ex03_helpers.py" in AUTHORITATIVE_DEFINITION_PATHS
    assert all((ROOT / path).is_file() for path in AUTHORITATIVE_DEFINITION_PATHS)


def test_checksum_normalizes_windows_and_linux_line_endings(tmp_path: Path) -> None:
    linux_root = tmp_path / "linux"
    windows_root = tmp_path / "windows"
    for relative_path in AUTHORITATIVE_DEFINITION_PATHS:
        linux_path = linux_root / relative_path
        windows_path = windows_root / relative_path
        linux_path.parent.mkdir(parents=True, exist_ok=True)
        windows_path.parent.mkdir(parents=True, exist_ok=True)
        linux_path.write_bytes(b"first\nsecond\n")
        windows_path.write_bytes(b"first\r\nsecond\r\n")

    assert calculate_card_database_checksum(linux_root) == calculate_card_database_checksum(
        windows_root
    )
