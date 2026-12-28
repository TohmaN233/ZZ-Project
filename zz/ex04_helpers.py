from __future__ import annotations

from copy import copy
from typing import Any, Callable, Iterable

from zz.card_identity import explicit_card_equivalence_pairs
from zz.cards import CARD_REGISTRY
from zz.effects import EffectCondition, EffectSpec, EffectTiming
from zz.enums import AreaType, CardType, Color, Keyword, TriggerTiming
from zz.ex03_helpers import has_race, is_on_field, opponent_of, require_engine
from zz.model import Card, CardInstance, Context, Player, card_color
from zz.pc01 import _card_from_row


EX04C_BY_ID = dict(explicit_card_equivalence_pairs("ex04"))
_EX04C_IDS = frozenset(EX04C_BY_ID.values())


def ex04_print_id(source: CardInstance, card_id: str) -> str:
    """Generated tokens use the same printing as the card creating them."""
    return EX04C_BY_ID[card_id] if source.card.id in _EX04C_IDS else card_id


def ex04_token_effect(source: CardInstance, token_id: str, text: str) -> str:
    """Follow-up steps are built after the printed effects have been registered."""
    printed_id = ex04_print_id(source, token_id)
    return text.replace(CARD_REGISTRY[token_id].name_jp, CARD_REGISTRY[printed_id].name_jp)


def has_all_races(card_or_ci: Card | CardInstance, *races: str) -> bool:
    card = getattr(card_or_ci, "card", card_or_ci)
    card_races = set((getattr(card, "race_jp", "") or "").split("|"))
    return all(race in card_races for race in races if race)


def has_morph_trigger(card_or_ci: Card | CardInstance) -> bool:
    """Strictly check EX:04 【変身時】 (ON_MORPH), distinct from PC02R ON_TRANSFORM."""
    card = getattr(card_or_ci, "card", card_or_ci)
    return any(getattr(effect, "timing", None) is EffectTiming.ON_MORPH for effect in getattr(card, "effects", ()))


def has_summon_or_morph_trigger(card_or_ci: Card | CardInstance) -> bool:
    card = getattr(card_or_ci, "card", card_or_ci)
    if has_morph_trigger(card):
        return True
    if any(getattr(effect, "timing", None) is EffectTiming.ON_SUMMON for effect in getattr(card, "effects", ())):
        return True
    return (
        getattr(card, "type", None) is CardType.F_MINION
        and any(getattr(trig, "when", None) is TriggerTiming.ON_PLAY for trig in getattr(card, "triggers", ()))
    )


def build_token_card(row: dict[str, Any]) -> Card:
    """Build an EX:04 Minion Token row cleanly without modifying PC01's table."""
    synth = dict(row)
    synth["card_type"] = "field_minion"
    card = _card_from_row(synth, infer_effects=False)
    card.is_token = True
    card.deck_buildable = False
    return card


def blessing_host(source: CardInstance) -> CardInstance | None:
    """Return attached host Field Minion if source is currently Blessing it, else None."""
    if source.area is not AreaType.BLESSING:
        return None
    owner = getattr(source, "owner", None)
    if owner is None:
        return None
    hosts = [host for host in owner.field if host.area is AreaType.FIELD and source in host.blessings]
    if len(hosts) != 1:
        return None
    return hosts[0]


def bless_color_and_race(color: Color, race: str = "仮面") -> Callable[[CardInstance, CardInstance, Any], bool]:
    def condition(_mana: CardInstance, host: CardInstance, _state: Any) -> bool:
        return (
            host.card.type is CardType.F_MINION
            and card_color(host.card) is color
            and has_race(host, race)
        )

    return condition


def bless_race(race: str = "仮面") -> Callable[[CardInstance, CardInstance, Any], bool]:
    def condition(_mana: CardInstance, host: CardInstance, _state: Any) -> bool:
        return host.card.type is CardType.F_MINION and has_race(host, race)

    return condition


def bless_min_cost(min_cost: int) -> Callable[[CardInstance, CardInstance, Any], bool]:
    def condition(_mana: CardInstance, host: CardInstance, _state: Any) -> bool:
        return host.card.type is CardType.F_MINION and sum(host.card.cost.values()) >= min_cost

    return condition


def configure_ex04_base_minion(
    card: Card,
    row: dict[str, Any],
    *,
    bless_condition: Callable[[CardInstance, CardInstance, Any], bool],
    granted_keywords: Iterable[Keyword] = (),
) -> None:
    """Configure an EX:04 Base Minion with Boost without double-counting TSV bp/dp."""
    del row
    if Keyword.KAGO not in card.keywords:
        card.keywords.append(Keyword.KAGO)
    card.bless_condition = bless_condition
    for keyword in granted_keywords:
        if keyword not in card.keywords:
            card.keywords.append(keyword)


def can_morph_now(
    engine: Any,
    host: CardInstance,
    *,
    colors: tuple[Color, ...],
    races: tuple[str, ...],
) -> bool:
    if engine is None or not is_on_field(host):
        return False
    if not engine.can_morph_minion(host.owner, host):
        return False
    return bool(engine.eligible_morph_deck_targets(host.owner, colors=colors, races=races))


def _resolve_morph_host(source: CardInstance, effect: EffectSpec | None = None) -> CardInstance | None:
    if effect is not None and effect.params.get("granted_by_blessing"):
        return blessing_host(source)
    return source if is_on_field(source) else None


def make_morph_effect_spec(
    *,
    timing: EffectTiming,
    condition: EffectCondition,
    colors: tuple[Color, ...],
    races: tuple[str, ...] = ("仮面",),
    optional: bool = True,
    official_effect: str,
    official_timing: str,
    active_areas: tuple[AreaType, ...] = (AreaType.FIELD,),
    granted_by_blessing: bool = False,
    extra_params: dict[str, Any] | None = None,
) -> EffectSpec:
    allowed_colors = tuple(colors)
    required_races = tuple(races)

    def fn(source: CardInstance, state: Any, _ctx: Context) -> None:
        engine = getattr(state, "engine", None)
        if engine is None:
            return
        host = _resolve_morph_host(source, spec)
        if host is None or not is_on_field(host):
            return
        engine.morph_from_deck(
            host,
            colors=allowed_colors,
            races=required_races,
            optional=optional,
        )

    params: dict[str, Any] = {
        "colors_any": allowed_colors,
        "races_all": required_races,
        "max_cost_from_owner_base_count": True,
        "morph_from_deck": True,
    }
    if granted_by_blessing:
        params["granted_by_blessing"] = True
    if extra_params:
        params.update(extra_params)

    spec = EffectSpec(
        timing,
        fn,
        condition=condition,
        target_kind="deck_field_minion",
        min_targets=0 if optional else 1,
        max_targets=1,
        optional=optional,
        params=params,
        official_effect=official_effect,
        official_timing=official_timing,
        active_areas=active_areas,
    )
    return spec


def register_damage_morph(
    card: Card,
    *,
    colors: tuple[Color, ...],
    races: tuple[str, ...] = ("仮面",),
    official_effect: str,
    official_timing: str = "自分のターン",
) -> None:
    allowed_colors = tuple(colors)
    required_races = tuple(races)

    def condition(source: CardInstance, state: Any, ctx: Context) -> bool:
        engine = getattr(state, "engine", None)
        return bool(
            engine is not None
            and is_on_field(source)
            and state.active is source.owner
            and ctx.source is source
            and getattr(ctx, "damage_amount", 0) > 0
            and can_morph_now(engine, source, colors=allowed_colors, races=required_races)
        )

    for timing in (EffectTiming.ON_DAMAGE_PLAYER, EffectTiming.ON_DAMAGE_FORCE):
        card.effects.append(
            make_morph_effect_spec(
                timing=timing,
                condition=condition,
                colors=allowed_colors,
                races=required_races,
                optional=True,
                official_effect=official_effect,
                official_timing=official_timing,
                extra_params={"announcement_group": "ex04_damage_morph"},
            )
        )


def enqueue_morph_step(
    host: CardInstance,
    state: Any,
    *,
    colors: tuple[Color, ...],
    races: tuple[str, ...] = ("仮面",),
    optional: bool = False,
    official_effect: str,
    official_timing: str,
) -> None:
    """Enqueue an EX:04 Morph choice after a prerequisite step (e.g. paid cost / mill)."""
    engine = getattr(state, "engine", None)
    if engine is None or not is_on_field(host):
        return
    if not can_morph_now(engine, host, colors=colors, races=races):
        if not optional:
            engine.rng.shuffle(host.owner.deck)
        return

    def still_ready(source: CardInstance, st: Any, _ctx: Context) -> bool:
        return can_morph_now(getattr(st, "engine", None), source, colors=colors, races=races)

    step = make_morph_effect_spec(
        timing=EffectTiming.ON_MORPH,
        condition=still_ready,
        colors=colors,
        races=races,
        optional=optional,
        official_effect=official_effect,
        official_timing=official_timing,
    )
    engine.triggers.enqueue_source_effects(
        host,
        EffectTiming.ON_MORPH,
        Context(controller=host.owner, source=host),
        [step],
        after_pending=True,
    )


def configure_ex04_bike_card(
    card: Card,
    row: dict[str, Any],
    *,
    mana_color: Color,
    place_official_effect: str,
    extra_morph_official_effect: str,
) -> None:
    """Shared EX:04 Bike Base Minion (Cost>=2 Boost, +1 movement on Base entry, extra Morph + self-banish + mana)."""
    configure_ex04_base_minion(card, row, bless_condition=bless_min_cost(2))

    def _placed_with_mask_minion(source: CardInstance, _state: Any, ctx: Context) -> bool:
        return (
            ctx.source is source
            and source.area is AreaType.BASE
            and source in source.owner.base
            and any(has_race(minion, "仮面") for minion in source.owner.field if minion.area is AreaType.FIELD)
        )

    def _gain_movement(source: CardInstance, state: Any, _ctx: Context) -> None:
        if source.area is AreaType.BASE and source in source.owner.base:
            source.owner.movement_right_count += 1

    def _extra_morph_active(source: CardInstance, state: Any, _ctx: Context) -> bool:
        host = blessing_host(source)
        return host is not None and state.active is host.owner

    def _extra_morph_followup_cond(source: CardInstance, state: Any, ctx: Context) -> bool:
        host = blessing_host(source)
        return (
            host is not None
            and state.active is host.owner
            and ctx.source is host
            and getattr(ctx, "ex04_prior_morph_count", 0) >= 1
        )

    def _banish_and_place_mana(source: CardInstance, state: Any, ctx: Context) -> None:
        engine = getattr(state, "engine", None)
        if engine is None:
            return
        host = blessing_host(source)
        if host is None or state.active is not host.owner:
            return
        if getattr(ctx, "ex04_prior_morph_count", 0) < 1:
            return
        owner = source.owner
        replace_iid = engine.select_base_replacement_iid(owner, source)
        engine.banish_blessing_mana(host, source, source=source)
        engine.place_generated_colorless_mana(
            owner,
            replace_base_iid=replace_iid,
            rested=False,
            mana_color=mana_color,
        )

    card.effects.extend(
        [
            EffectSpec(
                EffectTiming.ON_PLACE_BASE,
                _gain_movement,
                condition=_placed_with_mask_minion,
                active_areas=(AreaType.BASE,),
                official_effect=place_official_effect,
                official_timing="配置時",
                official_condition="ベース",
            ),
            EffectSpec(
                EffectTiming.CONTINUOUS,
                lambda _s, _st, _ctx: None,
                condition=_extra_morph_active,
                active_areas=(AreaType.BLESSING,),
                params={
                    "granted_by_blessing": True,
                    "ex04_allow_extra_morph_on_own_turn": True,
                },
                official_effect=extra_morph_official_effect,
                official_timing="自分のターン",
                official_condition="付与能力",
            ),
            EffectSpec(
                EffectTiming.ON_MORPH,
                _banish_and_place_mana,
                condition=_extra_morph_followup_cond,
                active_areas=(AreaType.BLESSING,),
                params={
                    "granted_by_blessing": True,
                    "place_outside_base_amount": 1,
                    "ex04_mana_color": mana_color,
                },
                official_effect=extra_morph_official_effect,
                official_timing="自分のターン",
                official_condition="付与能力",
            ),
        ]
    )


def register_trash_return_on_morph(card: Card, *, official_effect: str) -> None:
    """《トラッシュ》自分のミニオンが変身するたび、このカードを手札に戻す。この効果は重複しない。"""
    non_stacking_key = f"ex04_trash_return_on_morph:{card.name_jp}"

    def _can_return(source: CardInstance, _state: Any, ctx: Context) -> bool:
        return (
            source.area is AreaType.TRASH
            and source in source.owner.trash
            and ctx.controller is source.owner
        )

    def _return_self(source: CardInstance, state: Any, _ctx: Context) -> None:
        engine = getattr(state, "engine", None)
        if engine is None or source.area is not AreaType.TRASH or source not in source.owner.trash:
            return
        engine.add_to_hand(source.owner, source, from_area=AreaType.TRASH)

    card.effects.append(
        EffectSpec(
            EffectTiming.ON_MORPH,
            _return_self,
            condition=_can_return,
            active_areas=(AreaType.TRASH,),
            params={"non_stacking_key": non_stacking_key},
            official_effect=official_effect,
            official_timing="変身時",
            official_condition="トラッシュ",
        )
    )


def register_retreat_rested(card: Card) -> None:
    """このミニオンはベースに移動するとき、レスト状態で移動する。"""

    def _self_moved_to_base(source: CardInstance, _state: Any, ctx: Context) -> bool:
        return ctx.source is source and source.area is AreaType.BASE

    def _rest_self(source: CardInstance, state: Any, ctx: Context) -> None:
        if ctx.source is source and source.area is AreaType.BASE:
            engine = getattr(state, "engine", None)
            if engine is not None:
                engine.rest_target(source)

    card.effects.append(
        EffectSpec(
            EffectTiming.MOVE_TO_BASE,
            _rest_self,
            condition=_self_moved_to_base,
            active_areas=(AreaType.BASE,),
            official_effect="このミニオンはベースに移動するとき、レスト状態で移動する。",
            official_timing="常時",
        )
    )


def refresh_self_on_morph_spec(
    *,
    official_effect: str = "このミニオンをアクティブにする。",
    official_timing: str = "変身時",
) -> EffectSpec:
    def _cond(source: CardInstance, _state: Any, ctx: Context) -> bool:
        return ctx.source is source and is_on_field(source)

    def _fn(source: CardInstance, state: Any, _ctx: Context) -> None:
        engine = getattr(state, "engine", None)
        if engine is not None and is_on_field(source):
            engine.refresh_target(source)

    return EffectSpec(
        EffectTiming.ON_MORPH,
        _fn,
        condition=_cond,
        active_areas=(AreaType.FIELD,),
        official_effect=official_effect,
        official_timing=official_timing,
    )


def clone_effect_for_copied_morph(effect: EffectSpec) -> EffectSpec:
    """Clone an ON_MORPH EffectSpec so another Minion (e.g. Thouser) can fire it cleanly."""
    cloned_params = dict(effect.params)
    cloned_params.pop("non_stacking_key", None)
    cloned_params.pop("once_per_turn_flag", None)
    return EffectSpec(
        EffectTiming.ON_MORPH,
        effect.fn,
        condition=lambda source, _state, _ctx: is_on_field(source),
        target_kind=effect.target_kind,
        min_targets=effect.min_targets,
        max_targets=effect.max_targets,
        optional=effect.optional,
        template_id=effect.template_id,
        params=cloned_params,
        official_effect=effect.official_effect,
        official_timing=effect.official_timing,
        official_condition=effect.official_condition,
        active_areas=(AreaType.FIELD,),
        pre_target_fn=effect.pre_target_fn,
        target_kind_resolver=effect.target_kind_resolver,
        polarity=effect.polarity,
        apply_vfx=effect.apply_vfx,
    )
