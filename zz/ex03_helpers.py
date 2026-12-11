"""Shared reusable card-level helpers for the EX:03 Battle Spirits Field Minion expansion."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from zz.effects import EffectTiming, effect_once_per_turn_used
from zz.engine import BASE_CAP, IllegalActionError
from zz.enums import AreaType, CardType, Color, Keyword
from zz.model import Card, CardInstance, Context, ForceInstance, Player

CORE_ID = "colorless_00_00_04_03"
BRAVE_RACE = "ブレイヴ"
BS_RACE = "BS"
CARD_BATTLER_RACE = "カードバトラー"
ZODIAC_DEITY_RACE = "光導"
GOLEM_RACE = "ゴレイム"
GIANT_RACE = "ジャイアント"
DEFAULT_MANA_COLOR_CHOICES: tuple[Color, ...] = (
    Color.RED,
    Color.YELLOW,
    Color.WHITE,
    Color.GREEN,
    Color.BLUE,
    Color.PURPLE,
)
_PENDING_MANA_COLOR_PREFIX = "pending_mana_color:"


def require_engine(state: Any, card_id: str):
    """Return the active Engine attached to state or raise RuntimeError."""
    engine = getattr(state, "engine", None)
    if engine is None:
        raise RuntimeError(f"{card_id} requires an Engine")
    return engine


def is_on_field(source: CardInstance) -> bool:
    """Return True when source is currently in its owner's Field."""
    return source.area is AreaType.FIELD and source in source.owner.field


def has_race(card_or_instance: Card | CardInstance, race: str) -> bool:
    """Return True if the card or CardInstance includes the exact pipe-delimited race."""
    card = card_or_instance.card if isinstance(card_or_instance, CardInstance) else card_or_instance
    return bool(race) and race in (card.race_jp or "").split("|")


def has_any_blessing(target: CardInstance) -> bool:
    """Return True if target currently has at least one active Blessing attached."""
    return any(
        mana.area is AreaType.BLESSING and mana.owner is target.owner
        for mana in target.blessings
    )


def has_core_blessing(target: CardInstance) -> bool:
    """Return True if target currently has a Core Blessing attached."""
    return any(
        mana.area is AreaType.BLESSING
        and mana.owner is target.owner
        and mana.card.id == CORE_ID
        for mana in target.blessings
    )


def has_brave_blessing(target: CardInstance) -> bool:
    """Return True if target currently has a Brave-race Blessing attached."""
    return any(
        mana.area is AreaType.BLESSING
        and mana.owner is target.owner
        and has_race(mana.card, BRAVE_RACE)
        for mana in target.blessings
    )


def opponent_of(state: Any, owner: Player) -> Player:
    """Return the opposing Player from GameState."""
    idx = state.players.index(owner)
    return state.players[1 - idx]


def base_mana_color_count(owner: Player, state: Any, color: Color) -> int:
    """Count Base Mana cards/tokens owned by owner currently producing color."""
    engine = require_engine(state, "base_mana_color_count")
    return sum(
        1
        for mana in owner.base
        if mana.area is AreaType.BASE and engine._mana_color_of(mana) is color
    )


def distinct_colored_mana_count(owner: Player, state: Any) -> int:
    """Count distinct non-colorless Mana colors currently in owner's Base."""
    engine = require_engine(state, "distinct_colored_mana_count")
    colors = {
        engine._mana_color_of(mana)
        for mana in owner.base
        if mana.area is AreaType.BASE
    }
    colors.discard(Color.COLORLESS)
    return len(colors)


def all_mana_rested(owner: Player) -> bool:
    """Return True when every Mana currently in owner's Base is rested."""
    return all(mana.rested for mana in owner.base if mana.area is AreaType.BASE)


def register_cost_reduction(
    card: Card,
    colors: Iterable[Color],
    *,
    keyword: bool = True,
) -> None:
    """Register shared PC04/EX03 Color Cost Reduction on card."""
    color_set = frozenset(colors)
    if not color_set:
        raise ValueError(f"{card.id} cost reduction requires at least one color")
    if keyword and Keyword.COST_REDUCTION not in card.keywords:
        card.keywords.append(Keyword.COST_REDUCTION)
    card.cost_reduction_colors = color_set


def place_cores_to_base(
    source: CardInstance,
    state: Any,
    amount: int,
    *,
    rested: bool = True,
    owner: Player | None = None,
) -> list[CardInstance]:
    """Place count copies of Core from outside the game into owner's Base."""
    if amount <= 0:
        return []
    engine = require_engine(state, source.card.id)
    recipient = owner or source.owner
    replacements_needed = min(amount, max(0, len(recipient.base) + amount - BASE_CAP))
    if replacements_needed:
        selected = engine.select_target(
            recipient,
            "ally_base",
            replacements_needed,
            replacements_needed,
            source=None,
        )
        chosen: list[CardInstance] = []
        for card in selected:
            if card in recipient.base and card not in chosen:
                chosen.append(card)
        if len(chosen) < replacements_needed:
            raise IllegalActionError(
                f"base cap {BASE_CAP} reached; choose {replacements_needed} replacements"
            )
        for card in chosen:
            engine._eject_base_card(recipient, card, reason="replacement")
    placed: list[CardInstance] = []
    for _ in range(amount):
        placed.append(
            engine.add_card_from_outside_to_base(
                recipient,
                CORE_ID,
                source=source,
                rested=rested,
            )
        )
    return placed


def convert_colorless_mana_to_core(
    source: CardInstance,
    state: Any,
    *,
    owner: Player | None = None,
    optional: bool = False,
) -> CardInstance | None:
    """Convert one owned colorless non-Minion Base Mana into Core."""
    engine = require_engine(state, source.card.id)
    recipient = owner or source.owner
    targets = engine.select_target(
        recipient,
        "ally_colorless_nonminion_mana",
        0 if optional else 1,
        1,
        source=source,
    )
    if not targets:
        return None
    target = targets[0]
    if target not in recipient.base:
        return None
    engine.convert_mana_to_core(recipient, target, source=source)
    return target


def convert_colorless_mana_to_chosen_color(
    source: CardInstance,
    state: Any,
    *,
    allowed_colors: Iterable[Color] = DEFAULT_MANA_COLOR_CHOICES,
    owner: Player | None = None,
    optional: bool = False,
) -> CardInstance | None:
    """Select one colorless non-Minion Base Mana and change its color to a chosen color."""
    engine = require_engine(state, source.card.id)
    recipient = owner or source.owner
    choices = tuple(allowed_colors) or DEFAULT_MANA_COLOR_CHOICES
    targets = engine.select_target(
        recipient,
        "ally_colorless_nonminion_mana",
        0 if optional else 1,
        1,
        source=source,
    )
    chosen_color: Color | None = None
    for flag in list(source.flags):
        if not flag.startswith(_PENDING_MANA_COLOR_PREFIX):
            continue
        source.flags.remove(flag)
        candidate = Color[flag.split(":", 1)[1]]
        if candidate in choices:
            chosen_color = candidate
    if not targets:
        return None
    target = targets[0]
    if target not in recipient.base:
        return None
    if chosen_color is None:
        chosen_color = engine.rng.choice(choices)
    target.mana_color_override = chosen_color
    engine.record_status_applied(target, "buff")
    return target


def attach_core_to_unblessed_bs_minion(
    source: CardInstance,
    state: Any,
    *,
    exclude_self: bool = True,
) -> CardInstance | None:
    """Attach one Core from outside onto an unblessed friendly BS Field Minion."""
    engine = require_engine(state, source.card.id)
    owner = source.owner
    kind = "other_ally_minion" if exclude_self else "ally_minion"
    targets = engine.select_target(
        owner,
        kind,
        1,
        1,
        filter_fn=lambda target: (
            target.area is AreaType.FIELD
            and target in owner.field
            and has_race(target.card, BS_RACE)
            and not has_any_blessing(target)
            and (not exclude_self or target is not source)
        ),
        source=source,
    )
    if not targets:
        return None
    return engine.attach_core_from_outside(targets[0], source=source)


def place_card_battler_base_minion_from_hand(
    source: CardInstance,
    state: Any,
    *,
    rested: bool = True,
    optional: bool = True,
) -> CardInstance | None:
    """Optionally place a Card Battler Base Minion from hand into Base and trigger ON_PLACE_BASE."""
    engine = require_engine(state, source.card.id)
    owner = source.owner
    targets = engine.select_target(
        owner,
        "hand_base_minion",
        0 if optional else 1,
        1,
        filter_fn=lambda target: has_race(target.card, CARD_BATTLER_RACE),
        source=source,
    )
    if not targets:
        return None
    chosen = targets[0]
    if chosen not in owner.hand:
        return None
    replace_base_iid = (
        engine.select_base_replacement_iid(owner, source=source)
        if len(owner.base) >= BASE_CAP
        else None
    )
    engine.put_base_minion_from_hand(
        owner,
        chosen,
        rested=rested,
        replace_base_iid=replace_base_iid,
    )
    place_ctx = Context(controller=owner, source=chosen)
    placed_effects = []
    if chosen.area is AreaType.BASE and chosen in owner.base:
        for effect in chosen.card.effects:
            if effect.timing is not EffectTiming.ON_PLACE_BASE:
                continue
            active_areas = getattr(effect, "active_areas", None)
            if active_areas is not None and chosen.area not in active_areas:
                continue
            if effect_once_per_turn_used(effect, chosen):
                continue
            if effect.condition and not effect.condition(chosen, engine.state, place_ctx):
                continue
            placed_effects.append(effect)
    engine.triggers.enqueue_source_effects(
        chosen,
        EffectTiming.ON_PLACE_BASE,
        place_ctx,
        placed_effects,
        after_pending=False,
    )
    if engine._effect_resolution_depth == 0:
        engine.triggers.resolve_all()
    return chosen


def optional_rest_own_force(
    source: CardInstance,
    state: Any,
    *,
    optional: bool = True,
) -> ForceInstance | None:
    """Select one active owned Force and rest it, returning the Force if it rested."""
    engine = require_engine(state, source.card.id)
    targets = engine.select_target(
        source.owner,
        "ally_force",
        0 if optional else 1,
        1,
        filter_fn=lambda force: not force.destroyed and not force.rested,
        source=source,
    )
    if not targets:
        return None
    force = targets[0]
    if force.destroyed or force.rested:
        return None
    engine.rest_target(force)
    return force if force.rested else None


def mill_opponent_top(
    source: CardInstance,
    state: Any,
    amount: int,
) -> list[CardInstance]:
    """Discard top amount cards from opponent's deck using Engine.mill_deck."""
    engine = require_engine(state, source.card.id)
    opponent = opponent_of(state, source.owner)
    return engine.mill_deck(opponent, max(0, amount), source=source)


def look_top_one_add_if_matches(
    source: CardInstance,
    state: Any,
    predicate: Callable[[CardInstance], bool],
) -> CardInstance | None:
    """Look at top 1 card of deck: add to hand if predicate holds, else place on bottom."""
    engine = require_engine(state, source.card.id)
    owner = source.owner
    if not owner.deck:
        return None
    top_card = owner.deck[0]
    selected = engine.select_target(
        owner,
        "top1_card",
        1,
        1,
        filter_fn=predicate,
        source=source,
    )
    candidate = selected[0] if selected and selected[0] is top_card else None
    if candidate is not None and candidate in owner.deck and predicate(candidate):
        owner.deck.remove(candidate)
        engine.reveal_card(owner, candidate, "deck_search")
        engine.add_to_hand(owner, candidate, from_area=AreaType.DECK)
        return candidate
    if top_card in owner.deck:
        owner.deck.remove(top_card)
        owner.deck.append(top_card)
    return None


def look_top_n_pick_to_hand(
    source: CardInstance,
    state: Any,
    *,
    top_n: int,
    target_kind: str = "top3_card",
    filter_fn: Callable[[CardInstance], bool] | None = None,
    optional: bool = True,
    shuffle_rest_to_bottom: bool = True,
) -> CardInstance | None:
    """Look at top_n cards of deck, reveal and add 1 matching pick to hand, bottom rest."""
    engine = require_engine(state, source.card.id)
    owner = source.owner
    window = list(owner.deck[:top_n])
    if not window:
        return None
    selected = engine.select_target(
        owner,
        target_kind,
        0 if optional else 1,
        1,
        filter_fn=filter_fn,
        source=source,
    )
    chosen = selected[0] if selected and selected[0] in window and selected[0] in owner.deck else None
    if chosen is not None:
        owner.deck.remove(chosen)
        engine.reveal_card(owner, chosen, "deck_search")
        engine.add_to_hand(owner, chosen, from_area=AreaType.DECK)
    remaining = [card for card in window if card is not chosen and card in owner.deck]
    for card in remaining:
        owner.deck.remove(card)
    if shuffle_rest_to_bottom:
        engine.rng.shuffle(remaining)
    owner.deck.extend(remaining)
    return chosen


def return_trash_magic_to_hand(
    source: CardInstance,
    state: Any,
    *,
    color: Color | None = None,
    max_cost: int | None = None,
    optional: bool = False,
) -> CardInstance | None:
    """Return one matching Magic card from owner's Trash to hand."""
    engine = require_engine(state, source.card.id)
    owner = source.owner

    def matches(candidate: CardInstance) -> bool:
        if color is not None and engine._card_color(candidate.card) is not color:
            return False
        if max_cost is not None and sum(candidate.card.cost.values()) > max_cost:
            return False
        return True

    targets = engine.select_target(
        owner,
        "trash_magic",
        0 if optional else 1,
        1,
        filter_fn=matches,
        source=source,
    )
    if not targets:
        return None
    chosen = targets[0]
    if chosen not in owner.trash:
        return None
    engine.add_to_hand(owner, chosen, from_area=AreaType.TRASH)
    return chosen


def destroyed_group(ctx: Context) -> tuple[CardInstance, ...]:
    """Return the simultaneous destruction batch carried on ctx."""
    if ctx.destroyed_group:
        return ctx.destroyed_group
    if isinstance(ctx.target, CardInstance):
        return (ctx.target,)
    return ()


def is_representative_destroy(
    matching: Iterable[CardInstance],
    ctx: Context,
) -> bool:
    """Return True once per batch destruction when ctx.target is the first matching card."""
    items = list(matching)
    return bool(items) and ctx.target is items[0]


def opponent_magic_untargetable(
    target: CardInstance,
    source: CardInstance | None,
    _state: Any,
) -> bool:
    """Card.effect_targetable predicate blocking opponent Magic selection."""
    return not (
        is_on_field(target)
        and source is not None
        and source.card.type is CardType.MAGIC
        and source.owner is not target.owner
    )


def is_self_placed_in_base(source: CardInstance, ctx: Context) -> bool:
    """Return True when ON_PLACE_BASE fired for source currently in its owner's Base."""
    return ctx.source is source and source.area is AreaType.BASE


def bless_bs_min_cost(min_cost: int) -> Callable[[CardInstance, CardInstance, Any], bool]:
    """Return a Boost predicate matching BS Minions with printed total cost >= min_cost."""

    def predicate(_mana: CardInstance, target: CardInstance, _state: Any) -> bool:
        return (
            target.card.type in (CardType.F_MINION, CardType.B_MINION)
            and has_race(target.card, BS_RACE)
            and sum(target.card.cost.values()) >= min_cost
        )

    return predicate


def configure_brave_card(
    card: Card,
    row: dict[str, Any],
    *,
    bless_condition: Callable[[CardInstance, CardInstance, Any], bool],
    granted_keywords: Iterable[Keyword] = (),
) -> None:
    """Apply canonical Brave Base Minion attributes and strip host-only granted keywords."""
    card.race_jp = BRAVE_RACE
    stripped = set(granted_keywords)
    if stripped:
        card.keywords = [kw for kw in card.keywords if kw not in stripped]
    if Keyword.KAGO not in card.keywords:
        card.keywords = [*card.keywords, Keyword.KAGO]
    card.bless_condition = bless_condition
    raw_bp = str(row.get("boost_bp") or "0").strip().lstrip("+")
    raw_dp = str(row.get("boost_dp") or "0").strip().lstrip("+")
    card.boost_bp = int(raw_bp) if raw_bp else 0
    card.boost_dp = int(raw_dp) if raw_dp else 0


def mill_own_top(
    source: CardInstance,
    state: Any,
    amount: int,
) -> list[CardInstance]:
    """Mill up to amount cards from owner's deck."""
    return require_engine(state, source.card.id).mill_deck(source.owner, amount, source=source)


def discard_all_hand_and_draw_to_opponent(source: CardInstance, state: Any) -> int:
    """Discard owner's entire hand; if >=1 discarded, draw to opponent's hand count."""
    engine = require_engine(state, source.card.id)
    owner = source.owner
    discarded = 0
    for card in list(owner.hand):
        engine.discard_from_hand(owner, card)
        discarded += 1
    if discarded <= 0:
        return 0
    opponent = opponent_of(state, owner)
    needed = max(0, len(opponent.hand) - len(owner.hand))
    if needed <= 0:
        return 0
    drawn = engine.draw(owner, needed)
    return len(drawn)


def look_top_n_add_all_matching(
    source: CardInstance,
    state: Any,
    *,
    top_n: int,
    predicate: Callable[[CardInstance], bool],
    target_kind: str | None = None,
    reveal_reason: str = "deck_search",
) -> list[CardInstance]:
    """Look at top_n cards of owner's deck, reveal & add ALL matching, bottom-shuffle rest."""
    engine = require_engine(state, source.card.id)
    owner = source.owner
    window = list(owner.deck[:top_n])
    if not window:
        return []
    resolved_kind = target_kind or f"top{top_n}_card"
    matching = [candidate for candidate in window if predicate(candidate)]
    chosen: list[CardInstance] = []
    if matching:
        chosen = engine.select_target(
            owner,
            resolved_kind,
            len(matching),
            len(matching),
            filter_fn=lambda candidate: candidate in window and predicate(candidate),
            source=source,
        )
    chosen_ids = {candidate.iid for candidate in chosen}
    added: list[CardInstance] = []
    for candidate in chosen:
        if candidate not in window or not predicate(candidate):
            raise RuntimeError(
                f"{source.card.id} selected a card outside its matching top-{top_n} window"
            )
        if candidate in owner.deck:
            owner.deck.remove(candidate)
            engine.reveal_card(owner, candidate, reveal_reason)
            engine.add_to_hand(owner, candidate, from_area=AreaType.DECK)
            added.append(candidate)
    remaining = [
        candidate for candidate in window
        if candidate.iid not in chosen_ids and candidate in owner.deck
    ]
    for card in remaining:
        owner.deck.remove(card)
    engine.rng.shuffle(remaining)
    for card in remaining:
        card.area = AreaType.DECK
        owner.deck.append(card)
    return added


def summon_matching_from_trash(
    source: CardInstance,
    state: Any,
    *,
    min_n: int,
    max_n: int,
    predicate: Callable[[CardInstance], bool],
    rested: bool = False,
) -> list[CardInstance]:
    """Select matching Field Minions from owner's Trash, then summon them to Field."""
    engine = require_engine(state, source.card.id)
    owner = source.owner
    targets = engine.select_target(
        owner,
        "trash_field_minion",
        min_n,
        max_n,
        filter_fn=predicate,
        source=source,
    )
    summoned: list[CardInstance] = []
    for target in targets:
        if target in owner.trash:
            engine.summon_from_trash(owner, target, rested=rested)
            summoned.append(target)
    return summoned


def activate_matching_own_minions(
    source: CardInstance,
    state: Any,
    predicate: Callable[[CardInstance], bool],
) -> list[CardInstance]:
    """Refresh all own Field Minions matching predicate."""
    engine = require_engine(state, source.card.id)
    refreshed: list[CardInstance] = []
    for minion in list(source.owner.field):
        if (
            minion.area is AreaType.FIELD
            and minion.card.type in (CardType.F_MINION, CardType.B_MINION)
            and predicate(minion)
            and engine.refresh_target(minion)
        ):
            refreshed.append(minion)
    return refreshed
