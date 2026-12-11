"""EX:03 Battle Spirits registry, assembled from independently authored card modules."""

from __future__ import annotations

import csv
from importlib import import_module
from pathlib import Path

from zz.cards import CARD_REGISTRY, register

_CARD_TSV = Path(__file__).with_name("ex03_data.tsv")
EX03_CARD_IDS = (
    'blue_00_00_EX03_00',
    'blue_00_00_EX03_01',
    'blue_00_00_EX03_02',
    'blue_00_00_EX03_03',
    'blue_00_00_EX03_04',
    'blue_00_01_EX03_00',
    'blue_01_01_EX03_00',
    'blue_02_01_EX03_00',
    'blue_03_01_EX03_00',
    'blue_03_02_EX03_00',
    'blue_03_02_EX03_01',
    'blue_04_01_EX03_00',
    'blue_06_01_EX03_00',
    'blue_07_01_EX03_00',
    'blue_07_01_EX03_01',
    'blue_08_01_EX03_00',
    'blue_08_01_EX03_01',
    'colorless_00_00_EX03_00',
    'colorless_03_01_EX03_00',
    'colorless_11_01_EX03_00',
    'green_00_00_EX03_00',
    'green_00_00_EX03_01',
    'green_00_00_EX03_02',
    'green_00_00_EX03_03',
    'green_00_00_EX03_04',
    'green_01_01_EX03_00',
    'green_01_01_EX03_01',
    'green_02_01_EX03_00',
    'green_02_02_EX03_00',
    'green_03_01_EX03_00',
    'green_03_01_EX03_01',
    'green_04_01_EX03_00',
    'green_04_02_EX03_00',
    'green_04_02_EX03_01',
    'green_06_01_EX03_00',
    'green_07_01_EX03_00',
    'green_10_01_EX03_00',
    'purple_08_01_EX03_00',
    'purple_10_01_EX03_00',
    'red_06_01_EX03_00',
    'red_08_01_EX03_00',
    'white_08_01_EX03_00',
    'white_09_01_EX03_00',
    'yellow_00_00_EX03_00',
    'yellow_00_00_EX03_01',
    'yellow_00_00_EX03_02',
    'yellow_00_00_EX03_03',
    'yellow_00_00_EX03_04',
    'yellow_01_01_EX03_00',
    'yellow_02_01_EX03_00',
    'yellow_02_01_EX03_01',
    'yellow_02_01_EX03_02',
    'yellow_02_01_EX03_03',
    'yellow_02_01_EX03_04',
    'yellow_02_02_EX03_00',
    'yellow_03_01_EX03_00',
    'yellow_05_01_EX03_00',
    'yellow_07_01_EX03_00',
    'yellow_07_01_EX03_01',
    'yellow_07_01_EX03_02',
    'yellow_08_02_EX03_00',
)
_MODULES = tuple((cid, f"zz.ex03_cards.{cid}") for cid in EX03_CARD_IDS)


def register_ex03_cards() -> list[str]:
    """Load EX:03 card definitions from TSV metadata and register card modules."""
    with _CARD_TSV.open(encoding="utf-8-sig", newline="") as handle:
        rows = {row["image_id"]: row for row in csv.DictReader(handle, delimiter="\t")}
    non_buildable_ids: set[str] = set()
    for card_id, module_name in _MODULES:
        if card_id not in rows:
            raise RuntimeError(f"missing EX:03 source row: {card_id}")
        if card_id in CARD_REGISTRY:
            raise RuntimeError(f"EX:03 card already registered: {card_id}")
        module = import_module(module_name)
        if module.CARD_ID != card_id:
            raise RuntimeError(f"EX:03 module identity mismatch: {module_name}")
        non_buildable_ids.update(getattr(module, "OUTSIDE_CARD_IDS", ()))
        non_buildable_ids.update(target for _, target in getattr(module, "LEVEL_UPGRADES", ()))
        card = module.build_card(rows[card_id])
        if card.id != card_id or card_id in CARD_REGISTRY:
            raise RuntimeError(f"EX:03 build_card contract failed: {card_id}")
        register(card)
        for effect in card.effects:
            outside_id = effect.params.get("obtained_from_outside")
            if outside_id:
                non_buildable_ids.add(outside_id)
    for card_id in non_buildable_ids:
        if card_id not in CARD_REGISTRY:
            raise RuntimeError(f"unknown EX:03 outside card: {card_id}")
        CARD_REGISTRY[card_id].deck_buildable = False
    return list(EX03_CARD_IDS)


def validate_ex03_completeness() -> list[str]:
    """Ensure every EX:03 LEVEL_UPGRADES / outside target is registered and non-buildable."""
    missing: list[str] = []
    for card_id, module_name in _MODULES:
        module = import_module(module_name)
        targets = set(getattr(module, "OUTSIDE_CARD_IDS", ()))
        targets.update(target for _, target in getattr(module, "LEVEL_UPGRADES", ()))
        card = CARD_REGISTRY.get(card_id)
        if card is not None:
            for effect in card.effects:
                outside_id = effect.params.get("obtained_from_outside")
                if outside_id:
                    targets.add(outside_id)
        for target_id in sorted(targets):
            if target_id not in CARD_REGISTRY or CARD_REGISTRY[target_id].deck_buildable:
                missing.append(target_id)
    return missing


register_ex03_cards()
