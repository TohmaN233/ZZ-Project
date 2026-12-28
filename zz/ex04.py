from __future__ import annotations

import csv
import importlib
import re
from copy import deepcopy
from pathlib import Path

from zz.cards import CARD_REGISTRY, register
from zz.enums import CardType
from zz.ex04_helpers import EX04C_BY_ID


_EX04_DATA_TSV = Path(__file__).with_name("ex04_data.tsv")
EX04_PACK_JP = "EX:04 KAMEN RIDER"


def _load_ex04_rows(path: Path = _EX04_DATA_TSV) -> tuple[dict[str, dict[str, str]], tuple[str, ...]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = [
            dict(row)
            for row in csv.DictReader(handle, delimiter="\t")
            if (row.get("pack_jp_official") or "") == EX04_PACK_JP
            and "_EX04_" in (row.get("image_id") or "")
        ]
    rows.sort(key=lambda row: (int(row.get("official_order") or 999999), row["image_id"].strip()))
    by_id = {row["image_id"].strip(): row for row in rows}
    ordered_ids = tuple(sorted(by_id))
    return by_id, ordered_ids


EX04_ROWS_BY_ID, EX04_CARD_IDS = _load_ex04_rows()


def discover_ex04_card_modules() -> tuple[str, ...]:
    # Frozen builds keep Python modules in an archive, without .py files on disk.
    return EX04_CARD_IDS


def register_ex04_cards() -> list[str]:
    registered: list[str] = []
    for card_id in discover_ex04_card_modules():
        row = EX04_ROWS_BY_ID.get(card_id)
        if row is None:
            raise ValueError(f"EX:04 card module {card_id!r} is not in authoritative ex04_data.tsv cohort")
        module = importlib.import_module(f"zz.ex04_cards.{card_id}")
        module_card_id = getattr(module, "CARD_ID", None)
        if module_card_id != card_id:
            raise ValueError(f"zz.ex04_cards.{card_id} exported mismatched CARD_ID={module_card_id!r}")
        card = module.build_card(row)
        if card.id != card_id:
            raise ValueError(f"zz.ex04_cards.{card_id}.build_card returned id={card.id!r}")
        if row.get("card_type") == "token_minion":
            card.is_token = True
            card.deck_buildable = False
        elif card.type is CardType.B_MINION:
            card.boost_bp = 0
            card.boost_dp = 0
        register(card)
        registered.append(card_id)
    return registered


def register_ex04c_cards() -> tuple[str, ...]:
    """Reuse the EX04 callbacks and keep each HEROIC_MASQUERADE face selectable."""
    if set(EX04C_BY_ID) != set(EX04_CARD_IDS):
        raise ValueError("EX04 needs one declared counterpart per card")
    path = Path(__file__).resolve().parents[1] / "data/cards_bilingual_v4.tsv"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = {row["image_id"]: row for row in csv.DictReader(handle, delimiter="\t")
                if row["pack_jp_official"] == "EX:04 HEROIC_MASQUERADE"}
    names = {CARD_REGISTRY[a].name_jp: rows[b]["name_jp"] for a, b in EX04C_BY_ID.items()}
    pattern = re.compile("|".join(re.escape(name) for name in sorted(names, key=len, reverse=True)))
    for original, variant in EX04C_BY_ID.items():
        row = rows[variant]
        if variant in CARD_REGISTRY or any(
            row[key] != EX04_ROWS_BY_ID[original][key]
            for key in ("card_type", "attribute", "colored_cost", "free_cost", "bp", "dp", "race_jp")
        ):
            raise ValueError(f"Invalid EX04 counterpart: {original} / {variant}")
        card = deepcopy(CARD_REGISTRY[original])
        card.id = variant
        card.name_jp = row["name_jp"]
        card.ability_jp = row["ability_jp"].replace("\\n", "\n")
        for effect in card.effects:
            if effect.official_effect:
                effect.official_effect = pattern.sub(lambda m: names[m[0]], effect.official_effect)
        register(card)
    return tuple(EX04C_BY_ID.values())


EX04_REGISTERED_IDS = tuple(register_ex04_cards())
EX04C_CARD_IDS = register_ex04c_cards()
