from __future__ import annotations

from typing import Any

from zz.enums import AreaType, CardType, Color
from zz.model import CardInstance, Player
from zz.pc01 import _card_from_row


CARD_ID = "white_09_01_04_00"
CORE_ID = "colorless_00_00_04_03"


def _white_free_cost_reduction(source: CardInstance, target: CardInstance, state: Any) -> int:
    if (
        source is not target
        or source.area is not AreaType.HAND
        or source.owner is not target.owner
    ):
        return 0
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} cost reduction requires an Engine")
    return -engine.pc04_cost_reduction(source.owner, {Color.WHITE})


def _blocks_opponent_magic(
    source: CardInstance,
    player: Player,
    magic: CardInstance,
    _state: Any,
) -> bool:
    return (
        source.area is AreaType.FIELD
        and source.owner is not player
        and magic.card.type is CardType.MAGIC
        and any(
            blessing.area is AreaType.BLESSING and blessing.card.id == CORE_ID
            for blessing in source.blessings
        )
    )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "コスト軽減：白\n"
        "【常時】\n"
        "このミニオンに「コア」が付与されている場合、相手はマジックカードを使用できない。"
    )
    card.cost_aura = _white_free_cost_reduction
    # The shared Engine must consult this live predicate in every Magic-use path.
    card.magic_use_restriction = _blocks_opponent_magic
    return card
