from __future__ import annotations

import csv
import importlib
from pathlib import Path

from zz.cards import CARD_REGISTRY, register
from zz.enums import CardType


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


EX04_REGISTERED_IDS = tuple(register_ex04_cards())
