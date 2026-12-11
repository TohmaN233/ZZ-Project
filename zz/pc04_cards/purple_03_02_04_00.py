from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType, CardType
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "purple_03_02_04_00"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _absorb_attacking_minion_power(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} Flash effect requires an Engine")
    flash_context = getattr(engine, "_flash_ctx", None)
    if not isinstance(flash_context, tuple) or len(flash_context) < 2 or flash_context[0] != "attack":
        return
    attacker = flash_context[1]
    if (
        not isinstance(attacker, CardInstance)
        or attacker.owner is source.owner
        or attacker.area is not AreaType.FIELD
        or attacker.card.type not in (CardType.F_MINION, CardType.B_MINION)
    ):
        return
    current_dp = max(0, engine.effective_dp(attacker))
    engine.heal(source.owner, current_dp)
    engine.modify_stat(attacker, dp_set=0, duration="turn")


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.ability_jp = (
        "【フラッシュ】相手のアタックしているミニオンのDP分、自分のプレイヤーを回復する。"
        "このターン中、そのミニオンのDPを0にする。"
    )
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_CAST_MAGIC,
            _absorb_attacking_minion_power,
            condition=_self_cast,
            official_effect=(
                "相手のアタックしているミニオンのDP分、自分のプレイヤーを回復する。"
                "このターン中、そのミニオンのDPを0にする。"
            ),
            official_timing="フラッシュ",
            active_areas=(AreaType.RESOLVING,),
        )
    )
    return card
