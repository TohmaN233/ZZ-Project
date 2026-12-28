from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import zz.decks  # noqa: F401
from tools import normalize_japanese_card_text as norm
from zz.cards import CARD_REGISTRY
from zz.effects import EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.ex04 import EX04_CARD_IDS, EX04_PACK_JP, discover_ex04_card_modules


COHORT_PATH = ROOT / "data/official_cardlist.tsv"
BILINGUAL_PATH = ROOT / "data/cards_bilingual_v4.tsv"
VERIFIED_PATH = ROOT / "data/card_ability_face_verified.tsv"
EX04_DATA_PATH = ROOT / "zz/ex04_data.tsv"
SCENARIO_DIR = ROOT / "tests/semantic_scenarios/ex04"
RUNNER_PATH = ROOT / "tools/run_semantic_scenario.py"

EXPECTED_TYPE_COUNTS = {
    "field_minion": 50,
    "base_minion": 9,
    "magic": 6,
    "token_minion": 3,
}

COLOR_MAP = {
    "RED": Color.RED,
    "YELLOW": Color.YELLOW,
    "WHITE": Color.WHITE,
    "GREEN": Color.GREEN,
    "BLUE": Color.BLUE,
    "PURPLE": Color.PURPLE,
    "COLORLESS": Color.COLORLESS,
}


def _load_tsv_by_id(path: Path, key: str = "image_id") -> dict[str, dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return {row[key].strip(): dict(row) for row in csv.DictReader(handle, delimiter="\t")}


def _verify_data_and_pngs() -> tuple[list[str], dict[str, dict[str, str]], list[str]]:
    errors: list[str] = []
    for required in ("docs/EX04_RULES.md", "docs/ex04_verified_spec.json"):
        if not (ROOT / required).is_file():
            errors.append(f"missing required doc {required}")

    with COHORT_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        cohort_ids = [row["image_id"].strip() for row in csv.DictReader(handle, delimiter="\t") if row["pack_jp_official"] == EX04_PACK_JP]

    if len(cohort_ids) != 68 or len(set(cohort_ids)) != 68:
        errors.append(f"official EX04 cohort must contain 68 unique IDs, got {len(cohort_ids)}")
    if any("_EX04c_" in cid for cid in cohort_ids):
        errors.append("official EX04 cohort contains forbidden _EX04c_ card")

    bilingual = _load_tsv_by_id(BILINGUAL_PATH)
    verified = _load_tsv_by_id(VERIFIED_PATH)
    ex04_data = _load_tsv_by_id(EX04_DATA_PATH)

    if set(ex04_data) != set(cohort_ids) or set(EX04_CARD_IDS) != set(cohort_ids):
        errors.append("zz/ex04_data.tsv does not strictly match official EX04 cohort 68 IDs")

    type_counts = {k: 0 for k in EXPECTED_TYPE_COUNTS}
    for cid in cohort_ids:
        row = bilingual.get(cid)
        drow = ex04_data.get(cid)
        vrow = verified.get(cid)
        if not row or not drow or not vrow:
            errors.append(f"missing TSV row for {cid}")
            continue
        if row.get("pack_jp_official") != EX04_PACK_JP:
            errors.append(f"{cid} has unexpected pack_jp_official={row.get('pack_jp_official')!r}")
        ctype = row.get("card_type", "")
        if ctype in type_counts:
            type_counts[ctype] += 1
        else:
            errors.append(f"{cid} has unexpected card_type={ctype!r}")
        text = norm.normalize_text(vrow["ability_jp"])
        if norm.integrity_findings(text):
            errors.append(f"{cid} Japanese text integrity findings: {norm.integrity_findings(text)}")
        if row["ability_jp"] != text or drow["ability_jp"] != text:
            errors.append(f"{cid} bilingual/ex04_data ability_jp differs from verified TSV")
        color_folder = (row.get("attribute") or row.get("color") or "").upper()
        png_path = ROOT / "asserts/ZENONZARD_CARDLIST" / color_folder / f"{cid}.png"
        if not png_path.is_file():
            errors.append(f"missing PNG {png_path}")

    if type_counts != EXPECTED_TYPE_COUNTS:
        errors.append(f"EX04 type counts {type_counts} != {EXPECTED_TYPE_COUNTS}")

    return cohort_ids, ex04_data, errors


def _verify_card_contract(cid: str, row: dict[str, str]) -> list[str]:
    errors: list[str] = []
    if cid not in CARD_REGISTRY:
        return [f"{cid} missing from CARD_REGISTRY"]
    card = CARD_REGISTRY[cid]
    expected_color = COLOR_MAP[(row.get("attribute") or row.get("color") or "").upper()]
    if card.printed_color is not expected_color:
        errors.append(f"{cid}: printed_color {card.printed_color} != {expected_color}")
    ctype = row["card_type"]
    if ctype == "token_minion":
        if card.type is not CardType.F_MINION or not card.is_token or card.deck_buildable:
            errors.append(f"{cid}: token_minion metadata invalid")
    elif ctype == "base_minion":
        if card.type is not CardType.B_MINION or card.boost_bp != 0 or card.boost_dp != 0:
            errors.append(f"{cid}: base_minion boost_bp/dp must be 0 to prevent double-counting")
    elif ctype == "field_minion":
        if card.type is not CardType.F_MINION or card.is_token:
            errors.append(f"{cid}: field_minion metadata invalid")
    elif ctype == "magic":
        if card.type is not CardType.MAGIC:
            errors.append(f"{cid}: magic type invalid")
    if row.get("cost"):
        expected_total = int(row["cost"])
        if sum(card.cost.values()) != expected_total:
            errors.append(f"{cid}: total cost {sum(card.cost.values())} != {expected_total}")
    expected_bp = int(row["bp"]) if row.get("bp") else 0
    expected_dp = int(row["dp"]) if row.get("dp") else 0
    if card.bp != expected_bp or card.dp != expected_dp:
        errors.append(f"{cid}: stats ({card.bp}/{card.dp}) != ({expected_bp}/{expected_dp})")
    if (card.race_jp or "") != (row.get("race_jp") or ""):
        errors.append(f"{cid}: race_jp {card.race_jp!r} != {row.get('race_jp')!r}")

    for eff in card.effects:
        if eff.timing is EffectTiming.ON_TRANSFORM:
            errors.append(f"{cid}: EX04 must not use PC02R EffectTiming.ON_TRANSFORM")
        if eff.timing is not EffectTiming.CONTINUOUS and not eff.official_effect:
            errors.append(f"{cid}: EffectSpec {eff.timing} missing official_effect")
        if eff.params.get("granted_by_blessing") and eff.active_areas != (AreaType.BLESSING,):
            errors.append(f"{cid}: granted_by_blessing effect must set active_areas=(AreaType.BLESSING,)")
    return errors


def _run_scenarios(card_filter: set[str] | None = None) -> tuple[int, list[str]]:
    if not SCENARIO_DIR.is_dir():
        return 0, []
    spec = importlib.util.spec_from_file_location("run_semantic_scenario", RUNNER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    scenario_paths = sorted(SCENARIO_DIR.glob("*.json"))
    ran = 0
    failures: list[str] = []
    for spath in scenario_paths:
        raw = json.loads(spath.read_text(encoding="utf-8"))
        if card_filter is not None and raw.get("card_id") not in card_filter:
            continue
        ran += 1
        result = mod.ScenarioRunner(spath, ROOT).run()
        if result.get("result") != "passed":
            failures.append(f"{spath.name}: {result}")
    return ran, failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify EX:04 KAMEN RIDER pack implementation.")
    parser.add_argument("--allow-partial", action="store_true", help="Allow <68 cards implemented (Stage 1 pilots).")
    args = parser.parse_args()

    cohort_ids, ex04_data, errors = _verify_data_and_pngs()
    discovered = discover_ex04_card_modules()
    for cid in discovered:
        if "_EX04c_" in cid or cid not in ex04_data:
            errors.append(f"illegal module {cid} in zz/ex04_cards")

    expected_variants = {cid.replace("_EX04_", "_EX04c_") for cid in cohort_ids}
    actual_variants = {cid for cid in CARD_REGISTRY if "_EX04c_" in cid}
    if actual_variants != expected_variants:
        errors.append(f"EX04 counterpart mismatch: {sorted(actual_variants ^ expected_variants)}")

    if not args.allow_partial:
        missing = sorted(set(cohort_ids) - set(discovered))
        if missing:
            errors.append(f"unimplemented EX:04 cards ({len(missing)}): {missing}")

    for cid in discovered:
        if cid in ex04_data:
            errors.extend(_verify_card_contract(cid, ex04_data[cid]))

    ran_scenarios, scenario_failures = _run_scenarios(set(discovered) if args.allow_partial else None)
    errors.extend(scenario_failures)

    payload: dict[str, Any] = {
        "ok": not errors,
        "pack_id": "ex04",
        "cohort_total": len(cohort_ids),
        "implemented_count": len(discovered),
        "implemented_ids": list(discovered),
        "scenarios_ran": ran_scenarios,
        "errors": errors,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
