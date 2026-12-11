from __future__ import annotations

from typing import Any

from zz.effects import build_effect, EffectTiming
from zz.enums import CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_02_01_04_01"
CARD_BATTLER_RACE = "カードバトラー"


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _opponent_cannot_target(target: CardInstance, effect_source: CardInstance | None, _state: Any) -> bool:
    return effect_source is None or effect_source.owner is target.owner


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【召喚時】\n自分はデッキの中から種族「カードバトラー」を持つベース・ミニオンカード1枚を"
        "公開して手札に加えることができる。その後、自分のデッキをシャッフルする。\n"
        "【自分のターン】\nこのミニオンは［コスト軽減］で何色としても数えられる。\n"
        "【常時】\nこのミニオンは相手の効果で選択できない。"
    )
    card.effect_targetable = _opponent_cannot_target
    # The shared PC04 cost-reduction counter checks this marker only for its owner's turn.
    card.cost_reduction_any_color = True
    card.effects.append(build_effect(
        "search_deck_to_hand",
        EffectTiming.ON_SUMMON,
        condition=_self_summoned,
        target_kind="deck_base_minion",
        card_type=CardType.B_MINION,
        race=CARD_BATTLER_RACE,
        optional=True,
        official_effect=(
            "自分はデッキの中から種族「カードバトラー」を持つベース・ミニオンカード1枚を"
            "公開して手札に加えることができる。その後、自分のデッキをシャッフルする。"
        ),
        official_timing="召喚時",
    ))
    return card
