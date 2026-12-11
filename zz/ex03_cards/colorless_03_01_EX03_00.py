from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color
from zz.ex03_helpers import BS_RACE, convert_colorless_mana_to_chosen_color, has_race, require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_03_01_EX03_00"
_MANA_COLORS = (Color.RED, Color.YELLOW, Color.PURPLE)


def _self_summoned(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _self_retreated(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _is_hand_bs_minion(card: CardInstance) -> bool:
    return card.card.type in (CardType.F_MINION, CardType.B_MINION) and has_race(card.card, BS_RACE)


def _discard_bs_and_draw(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    targets = engine.select_target(
        source.owner,
        "hand_card",
        0,
        1,
        filter_fn=_is_hand_bs_minion,
        source=source,
    )
    if not targets or targets[0] not in source.owner.hand:
        return
    engine.discard_from_hand(source.owner, targets[0])
    engine.draw(source.owner, 2)


def _recolor_colorless_mana(source: CardInstance, state: Any, _ctx: Context) -> None:
    convert_colorless_mana_to_chosen_color(source, state, allowed_colors=_MANA_COLORS)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.extend(
        (
            EffectSpec(
                EffectTiming.ON_SUMMON,
                _discard_bs_and_draw,
                condition=_self_summoned,
                target_kind="hand_card",
                min_targets=0,
                max_targets=1,
                optional=True,
                params={
                    "race": BS_RACE,
                    "card_types": (CardType.F_MINION, CardType.B_MINION),
                },
                official_effect="自分の手札にある種族「BS」を持つミニオンカード1枚を破棄できる。そうした場合、自分はカードを2枚引く。",
                official_timing="召喚時",
                active_areas=(AreaType.FIELD,),
            ),
            EffectSpec(
                EffectTiming.MOVE_TO_BASE,
                _recolor_colorless_mana,
                condition=_self_retreated,
                target_kind="ally_colorless_nonminion_mana",
                min_targets=1,
                max_targets=1,
                params={"choose_mana_color": True, "allowed_mana_colors": _MANA_COLORS},
                official_effect="自分のミニオンカードでない無色マナ1つを、赤か黄か紫のマナに変更する。",
                official_timing="後退時",
                active_areas=(AreaType.BASE,),
            ),
        )
    )
    return card
