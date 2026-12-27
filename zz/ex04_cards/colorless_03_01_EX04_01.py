from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, Color
from zz.ex04_cards._shard2_local import engine_of, has_mask_mana
from zz.ex04_helpers import register_damage_morph
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "colorless_03_01_EX04_01"
_DRAW = "自分の種族「仮面」を持つマナがある場合、自分はカードを1枚引く。"


def _self_destroyed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return (
        (ctx.target is source or getattr(ctx, "effect_carrier", None) is source)
        and source.area is AreaType.TRASH
        and source in source.owner.trash
    )


def _self_morphed_in(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.FIELD and source in source.owner.field


def _draw_if_mask_mana(source: CardInstance, state: Any, ctx: Context) -> None:
    engine = engine_of(state)
    if engine is None:
        return
    if ctx.target is source or getattr(ctx, "effect_carrier", None) is source:
        if source.area is not AreaType.TRASH or source not in source.owner.trash:
            return
    elif not _self_morphed_in(source, state, ctx):
        return
    if has_mask_mana(source.owner):
        engine.draw(source.owner, 1)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    register_damage_morph(
        card,
        colors=(Color.COLORLESS,),
        races=("仮面", "ソルジャー"),
        official_effect="このミニオンがダメージを与えるたび、種族「仮面」と「ソルジャー」を持つ無色のミニオンに変身できる。",
    )
    for timing, label in ((EffectTiming.ON_DESTROY, "破壊時"), (EffectTiming.ON_MORPH, "変身時")):
        card.effects.append(
            EffectSpec(
                timing,
                _draw_if_mask_mana,
                condition=_self_destroyed if timing is EffectTiming.ON_DESTROY else _self_morphed_in,
                active_areas=(AreaType.FIELD, AreaType.TRASH) if timing is EffectTiming.ON_DESTROY else (AreaType.FIELD,),
                official_effect=_DRAW,
                official_timing=label,
            )
        )
    return card
