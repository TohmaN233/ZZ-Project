from __future__ import annotations

from typing import Any

from zz.enums import AreaType, CardType, Keyword
from zz.model import CardInstance
from zz.pc01 import _card_from_row


CARD_ID = "white_00_00_04_07"


def _blesses_bs_cost_four_plus(_mana: CardInstance, target: CardInstance, _state: Any) -> bool:
    return (
        target.card.type in (CardType.F_MINION, CardType.B_MINION)
        and "BS" in target.card.race_jp.split("|")
        and sum(target.card.cost.values()) >= 4
    )


def _protect_blessed_host_from_opponent_rest_or_destroy(
    mana: CardInstance,
    target: CardInstance,
    operation: str,
    _state: Any,
) -> bool:
    return (
        mana.area is AreaType.BLESSING
        and mana in target.blessings
        and target.area is AreaType.FIELD
        and target.card.type is CardType.F_MINION
        and operation in {"rest", "destroy"}
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "加護：「BS」＋コスト4以上\n《付与能力》\n【常時】\n"
        "このミニオンは相手の効果でレストせず、相手の効果で破壊されない。"
    )
    if Keyword.KAGO not in card.keywords:
        card.keywords.append(Keyword.KAGO)
    card.bless_condition = _blesses_bs_cost_four_plus
    card.boost_bp = int(str(row.get("boost_bp") or "0").strip())
    card.boost_dp = int(str(row.get("boost_dp") or "0").strip())
    card.effect_protection = _protect_blessed_host_from_opponent_rest_or_destroy
    return card
