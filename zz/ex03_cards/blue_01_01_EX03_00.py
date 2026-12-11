from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex03_helpers import require_engine
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_01_01_EX03_00"
_MAX_FORCE_LIFE = 2


def _self_retreated(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _refresh_low_life_force(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = require_engine(state, CARD_ID)
    targets = engine.select_target(
        source.owner,
        "ally_force",
        1,
        1,
        filter_fn=lambda force: not force.destroyed and force.life <= _MAX_FORCE_LIFE,
        source=source,
    )
    if not targets:
        return
    engine.refresh_target(targets[0])


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.retreat_enters_rested = True
    card.effects.append(
        EffectSpec(
            EffectTiming.MOVE_TO_BASE,
            _refresh_low_life_force,
            condition=_self_retreated,
            target_kind="ally_force",
            min_targets=1,
            max_targets=1,
            params={"force_max_life": _MAX_FORCE_LIFE},
            official_effect="自分のライフ2以下のフォース1つをアクティブにする。",
            official_timing="後退時",
            active_areas=(AreaType.BASE,),
        )
    )
    return card
