from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.pc01 import _card_from_row


CARD_ID = "colorless_01_01_EX04_02"
OFFICIAL = (
    "自分の移動権を1消費できる。消費した場合、自分のデッキの中から種族「仮面」を持つ"
    "ベース・ミニオンカード1枚をレスト状態でベースに置く。その後、自分のデッキをシャッフルする。"
)


def _can_pay(source, _state, ctx) -> bool:
    if ctx.source is not source or source.area is not AreaType.FIELD or source not in source.owner.field:
        return False
    if source.owner.movement_right_count < 1:
        return False
    return any(
        ci.card.type is CardType.B_MINION and "仮面" in (ci.card.race_jp or "").split("|")
        for ci in source.owner.deck
        if ci.area is AreaType.DECK
    )


def _pay_and_place(source, state, _ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None or source.area is not AreaType.FIELD or source not in source.owner.field:
        return
    if source.owner.movement_right_count < 1:
        return
    chosen = engine.select_target(source.owner, "deck_base_minion", 0, 1, source=source)
    if not chosen:
        return
    source.owner.movement_right_count -= 1
    replace_iid = engine.select_base_replacement_iid(source.owner, source)
    engine.place_from_deck_to_base(
        source.owner,
        chosen[0],
        rested=True,
        replace_base_iid=replace_iid,
    )
    engine.rng.shuffle(source.owner.deck)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.cannot_move = True
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _pay_and_place,
            condition=_can_pay,
            target_kind="deck_base_minion",
            min_targets=0,
            max_targets=1,
            optional=True,
            params={"self_event_only": True, "race": "仮面", "puts_targets_on_base": True},
            official_effect=OFFICIAL,
            official_timing="召喚時",
        )
    )
    return card
