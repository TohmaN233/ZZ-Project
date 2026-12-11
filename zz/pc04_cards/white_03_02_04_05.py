from __future__ import annotations

from typing import Any

from zz.effects import EffectSpec, EffectTiming
from zz.model import CardInstance, Context
from zz.pc01 import _card_from_row


CARD_ID = "white_03_02_04_05"
ENTRY_3_ID = "white_04_02_04_01"
OUTSIDE_CARD_IDS = (ENTRY_3_ID,)
FORCE_EFFECT_IMMUNITY_FLAG = "pc04_force_effect_target_immunity"


def _self_cast(source: CardInstance, _state: Any, ctx: Context) -> bool:
    return ctx.source is source


def _protect_forces_and_banish(source: CardInstance, state: Any, _ctx: Context) -> None:
    engine = state.engine
    if engine is None:
        raise RuntimeError(f"{CARD_ID} requires an Engine")
    opponent = state.players[1 - state.players.index(source.owner)]
    engine.prevent_force_damage_until_turn_end(
        source.owner,
        1,
        end_player=opponent,
        source=source,
    )
    source.owner.flags.add(FORCE_EFFECT_IMMUNITY_FLAG)
    engine.schedule_turn_end_effect(opponent, lambda: source.owner.flags.discard(FORCE_EFFECT_IMMUNITY_FLAG))
    engine.add_card_from_outside_to_hand(source.owner, ENTRY_3_ID)
    engine.banish_resolving_magic(source)


def build_card(row: dict[str, Any]):
    if str(row.get("image_id") or "").strip() != CARD_ID:
        raise ValueError(f"{CARD_ID} cannot build row {row.get('image_id')!r}")
    card = _card_from_row(row, infer_effects=False)
    card.race_jp = "アルカナ"
    card.deck_buildable = False
    card.ability_jp = (
        "このカードは種族「アルカナ」を持つ。\n【メイン】\n"
        "次の相手のターン終了時まで、自分のフォースに与えられるダメージを1軽減して、"
        "「このフォースは相手の効果で選択できない。」を与える。その後、このカードを除外して"
        "「ロイドの第3魔法：バニッシュ」1枚を手札に加える。"
    )
    card.effects.append(EffectSpec(
        timing=EffectTiming.ON_CAST_MAGIC,
        fn=_protect_forces_and_banish,
        condition=_self_cast,
        params={"outside_card_ids": [ENTRY_3_ID]},
        official_effect=(
            "次の相手のターン終了時まで、自分のフォースに与えられるダメージを1軽減して、"
            "「このフォースは相手の効果で選択できない。」を与える。その後、このカードを除外して"
            "「ロイドの第3魔法：バニッシュ」1枚を手札に加える。"
        ),
        official_timing="メイン",
    ))
    return card
