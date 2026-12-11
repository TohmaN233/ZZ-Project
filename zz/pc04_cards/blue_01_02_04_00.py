from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.model import Context
from zz.pc01 import _card_from_row


CARD_ID = "blue_01_02_04_00"


def _activate_evoker_mana(source, state, ctx) -> None:
    engine = getattr(state, "engine", None)
    if engine is None:
        return
    targets = engine.select_target(source.owner, "ally_base", source=source)
    if targets:
        mana = targets[0]
        engine.triggers.emit(
            EffectTiming.ON_PLACE_BASE,
            Context(controller=mana.owner, source=mana),
        )


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_CAST_MAGIC,
        fn=_activate_evoker_mana,
        target_kind="ally_base",
        min_targets=1,
        max_targets=1,
        params={"race": "エヴォーカー", "mana_color": "BLUE"},
        official_effect="自分の種族「エヴォーカー」を持つ青マナ1つを選択する。そのマナの【配置時】効果を発揮させる。",
        official_timing="メイン",
    ))
    return card
