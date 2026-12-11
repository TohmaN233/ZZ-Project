from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_01_02_04_00"
EVOKER_RACE = "エヴォーカー"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _evoker_mana_count(source: CardInstance, _state: Any, _ctx: Context) -> int:
    return sum(
        mana.area is AreaType.BASE and EVOKER_RACE in mana.card.race_jp.split("|")
        for mana in source.owner.base
    )


def _top_window_kind(source: CardInstance, state: Any, ctx: Context) -> str | None:
    count = _evoker_mana_count(source, state, ctx)
    return f"top{count}_card" if count > 0 else None


def _resolve_greed(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    owner = source.owner
    window = list(owner.deck[:_evoker_mana_count(source, state, ctx)])
    selected: list[CardInstance] = []
    if window:
        kind = _top_window_kind(source, state, ctx)
        if kind is not None:
            selected = engine.select_target(owner, kind, 1, 1, source=source)
    selected_ids = {card.iid for card in selected}
    for chosen in selected[:1]:
        if chosen not in owner.deck:
            raise RuntimeError(f"{CARD_ID} selected a card outside its top window")
        owner.deck.remove(chosen)
        engine.reveal_card(owner, chosen, "greed_top_card")
        engine.add_to_hand(owner, chosen, from_area=AreaType.DECK)
    rest = [card for card in window if card.iid not in selected_ids and card in owner.deck]
    for card in rest:
        owner.deck.remove(card)
    engine.rng.shuffle(rest)
    owner.deck.extend(rest)
    engine.banish_resolving_magic(source)


def _locks_own_cost(source: CardInstance, target: CardInstance, _state: Any) -> bool:
    return source is target and target.card.id == CARD_ID


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。\n"
        "このカードのコストは変動しない。\n"
        "【メイン】\n自分のデッキを上からX枚見て、その中の有色のカード1枚を公開して手札に加える。"
        "残りをランダムにデッキの下に戻す。Xは自分の種族「エヴォーカー」を持つマナの数と同じとする。"
        "その後、このカードを除外する。"
    )
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.cost_lock = _locks_own_cost
    card.effects.append(EffectSpec(
        EffectTiming.ON_CAST_MAGIC,
        _resolve_greed,
        condition=_self_cast,
        target_kind_resolver=_top_window_kind,
        min_targets=1,
        max_targets=1,
        params={"exclude_color": Color.COLORLESS},
        official_effect=(
            "自分のデッキを上からX枚見て、その中の有色のカード1枚を公開して手札に加える。"
            "残りをランダムにデッキの下に戻す。Xは自分の種族「エヴォーカー」を持つマナの数と同じとする。"
            "その後、このカードを除外する。"
        ),
        official_timing="メイン",
    ))
    return card
