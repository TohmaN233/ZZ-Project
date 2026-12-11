from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Keyword
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "red_00_00_04_05"
_NEXT_SUMMON_FLAG = "pc04_dan_next_bs_dragon"
_PENDING_AREAS = tuple(area for area in AreaType if area is not AreaType.OUTSIDE)


def _self_placed(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source and source.area is AreaType.BASE


def _convert_mana_to_core(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} placement requires an Engine")
    targets = engine.select_target(
        source.owner,
        "ally_colorless_nonminion_mana",
        1,
        1,
        source=source,
    )
    if targets:
        engine.convert_mana_to_core(source.owner, targets[0], source=source)


def _arm_next_summon(source: CardInstance, _state: Any, _ctx: Context) -> None:
    source.owner.flags.add(f"{_NEXT_SUMMON_FLAG}:{source.iid}")


def _is_next_own_bs_or_dragon_summon(source: CardInstance, state: Any, ctx: Context) -> bool:
    summoned = ctx.source
    return (
        f"{_NEXT_SUMMON_FLAG}:{source.iid}" in source.owner.flags
        and state.active is source.owner
        and isinstance(summoned, CardInstance)
        and summoned.owner is source.owner
        and summoned.area is AreaType.FIELD
        and summoned.card.type is CardType.F_MINION
        and any(race in summoned.card.race_jp.split("|") for race in ("BS", "ドラゴン"))
    )


def _buff_next_summon(source: CardInstance, state: Any, ctx: Context) -> None:
    summoned = ctx.source
    engine = state.engine
    if engine is None or not isinstance(summoned, CardInstance):
        raise RuntimeError(f"{CARD_ID} summon effect requires an Engine and a summoned Minion")
    source.owner.flags.discard(f"{_NEXT_SUMMON_FLAG}:{source.iid}")
    engine.modify_stat(summoned, bp_delta=200, duration="turn")
    engine.add_keyword(summoned, Keyword.RUSH, duration="turn")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "《ベース》\n【配置時】\n"
        "自分のミニオンカードでない無色マナ1つを「コア」に変更する。その後、このターン、"
        "次に召喚する自分の種族「BS」または「ドラゴン」を持つミニオンにBP+200と［襲撃］を付与する。\n"
        "《ベース》\nこのマナは移動できない。"
    )
    card.ability_en = (
        "<Base> [When Placed]\nChange one of your colorless Mana that is not a Minion card into a Core. "
        "Then, this turn, the next BS or Dragon Minion you summon gets +200 BP and Rush.\n"
        "<Base>\nThis Mana cannot move."
    )
    card.cannot_move = True
    card.effects.extend((
        EffectSpec(
            EffectTiming.ON_PLACE_BASE,
            _convert_mana_to_core,
            condition=_self_placed,
            target_kind="ally_colorless_nonminion_mana",
            min_targets=1,
            max_targets=1,
            official_effect="自分のミニオンカードでない無色マナ1つを「コア」に変更する。",
            official_timing="配置時",
            active_areas=(AreaType.BASE,),
        ),
        EffectSpec(
            EffectTiming.ON_PLACE_BASE,
            _arm_next_summon,
            condition=_self_placed,
            official_effect=(
                "このターン、次に召喚する自分の種族「BS」または「ドラゴン」を持つミニオンに"
                "BP+200と［襲撃］を付与する。"
            ),
            official_timing="配置時",
            active_areas=(AreaType.BASE,),
        ),
        EffectSpec(
            EffectTiming.ON_SUMMON,
            _buff_next_summon,
            condition=_is_next_own_bs_or_dragon_summon,
            params={"pc04_pending_next_summon": "BS|ドラゴン", "pc04_next_summon_flag": _NEXT_SUMMON_FLAG},
            official_effect="次に召喚する自分の種族「BS」または「ドラゴン」を持つミニオンにBP+200と［襲撃］を付与する。",
            official_timing="召喚時",
            active_areas=_PENDING_AREAS,
        ),
    ))
    return card
