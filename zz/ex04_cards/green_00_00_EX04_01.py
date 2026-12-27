from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.enums import AreaType
from zz.ex04_helpers import bless_race, blessing_host, configure_ex04_base_minion
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "green_00_00_EX04_01"
OFFICIAL = "相手のコスト7以下のミニオン1体をレストする。"


def _host_attacks(source: CardInstance, state: Any, ctx: Context) -> bool:
    host = blessing_host(source)
    return host is not None and ctx.source is host and state.active is host.owner


def _rest_cost_at_most_7(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = getattr(state, "engine", None)
    host = blessing_host(source)
    if engine is None or host is None or host.area is not AreaType.FIELD:
        return
    targets = engine.select_target(
        host.owner,
        "enemy_minion",
        1,
        1,
        source=source,
    )
    for target in targets:
        engine.rest_target(target)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    configure_ex04_base_minion(card, row, bless_condition=bless_race("仮面"))
    card.effects.append(
        EffectSpec(
            EffectTiming.ON_ATTACK,
            _rest_cost_at_most_7,
            condition=_host_attacks,
            target_kind="enemy_minion",
            min_targets=1,
            max_targets=1,
            active_areas=(AreaType.BLESSING,),
            params={
                "granted_by_blessing": True,
                "max_cost": 7,
                "protection_operation": "rest",
            },
            official_effect=OFFICIAL,
            official_timing="アタック時",
            official_condition="付与能力",
        )
    )
    return card
