from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_05_01_04_02"
ABILITY_JP = (
    "【破壊時】\n"
    "自分のトラッシュにある、「骸巨人ギ・ガッシャ」以外の種族「BS」または「デーモン」を持つ"
    "ミニオンカード1枚を手札に戻す。\n"
    "【加護時】\n"
    "自分のデッキを上から3枚破棄する。"
)
ABILITY_EN = (
    "[When Destroyed]\n"
    "Return one Minion card from your Trash that has the Race \"BS\" or \"Demon\", "
    "except \"CorpseGiant Gi-Gasha\", to your hand.\n"
    "[When Blessed]\nDiscard the top three cards of your deck."
)


def _self_destroyed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.target is source and source.area is AreaType.TRASH


def _return_eligible_minion(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    targets = engine.select_target(source.owner, "ally_trash_minion", 1, 1, source=source)
    if targets:
        engine.add_to_hand(source.owner, targets[0], from_area=AreaType.TRASH)


def _self_blessed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return (
        source.area is AreaType.FIELD
        and ctx.source is source
        and ctx.target is not None
        and ctx.target in source.blessings
    )


def _mill_three(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    engine.mill_deck(source.owner, 3, source=source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = ABILITY_JP
    card.ability_en = ABILITY_EN
    card.effects.extend(
        [
            EffectSpec(
                EffectTiming.ON_DESTROY,
                _return_eligible_minion,
                condition=_self_destroyed,
                target_kind="ally_trash_minion",
                min_targets=1,
                max_targets=1,
                params={
                    "card_types": (CardType.F_MINION, CardType.B_MINION),
                    "races_any": ("BS", "デーモン"),
                    "exclude_card_id": CARD_ID,
                },
                active_areas=(AreaType.TRASH,),
                official_effect="自分のトラッシュにある、「骸巨人ギ・ガッシャ」以外の種族「BS」または「デーモン」を持つミニオンカード1枚を手札に戻す。",
                official_timing="破壊時",
            ),
            EffectSpec(
                EffectTiming.ON_BLESS,
                _mill_three,
                condition=_self_blessed,
                official_effect="自分のデッキを上から3枚破棄する。",
                official_timing="加護時",
            ),
        ]
    )
    return card
