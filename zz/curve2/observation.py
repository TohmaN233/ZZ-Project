"""Visible-seat adapter shared by public High and legacy Curve2 actors."""

from __future__ import annotations

import operator
import random
from collections import Counter, defaultdict
from contextlib import contextmanager
from types import MethodType

from zz.cards import CARD_REGISTRY
from zz.enums import AreaType
from zz.greedy_ai import GreedyLegalPolicy
from zz.model import CardInstance


class ObservedLibrary(list):
    """Keep the owner's authorized look window across draws. A shuffle invalidates it."""

    def __init__(self, cards):
        super().__init__(cards)
        self.known = {}
        self.last_removed = None
        self.removals = 0

    def remember(self, cards):
        # Only called with the window that GameSession explicitly shows this seat.
        self.known.update(enumerate(cards))
        self.last_removed = None
        self.removals = 0

    def pop(self, index=-1):
        index = operator.index(index)
        length = len(self)
        result = super().pop(index)
        if index < 0:
            index += length
        self.last_removed = self.known.get(index)
        self.removals += 1
        self.known = {i - (i > index): c for i, c in self.known.items() if i != index}
        return result

    def remove(self, card):
        if card in self.known.values():
            self.pop(self.index(card))
        else:
            super().remove(card)
            # A search can remove a privately located card anywhere in the library.
            self.known.clear()
            self.last_removed = None
            self.removals += 1

    def insert(self, index, card):
        index = operator.index(index)
        index = max(0, len(self) + index) if index < 0 else min(index, len(self))
        super().insert(index, card)
        self.known = {i + (i >= index): c for i, c in self.known.items()}
        if self.removals == 1 and self.last_removed is card:
            self.known[index] = card
        self.last_removed = None
        self.removals = 0

    def append(self, card):
        self.insert(len(self), card)

    def extend(self, cards):
        super().extend(cards)
        # Rules can privately reshuffle the rest of a look window before appending.
        self.last_removed = None
        self.removals = 0

    def __setitem__(self, key, val):
        super().__setitem__(key, val)
        self.known.clear()
        self.last_removed = None
        self.removals = 0

    def __delitem__(self, key):
        super().__delitem__(key)
        self.known.clear()
        self.last_removed = None
        self.removals = 0


class DeckPrior:
    """Training-fold recipes, indexed only by public Forces and public cards."""

    def __init__(self, decks):
        self.by_forces = defaultdict(list)
        self.recipes = []
        for deck in decks:
            recipe = deck["recipe"]
            self.by_forces[tuple(sorted(deck["forces"]))].append(recipe)
            self.recipes.append(recipe)

    def __deepcopy__(self, memo):
        # Immutable after unpacking the training recipes.
        return self

    def compatible(self, forces, exposed):
        possible = self.by_forces.get(forces) or self.recipes
        overlaps = [sum(min(n, recipe.get(cid, 0)) for cid, n in exposed) for recipe in possible]
        best = max(overlaps)
        return [recipe for recipe, score in zip(possible, overlaps) if score == best]


def unknowns(recipe, exposed, count, rng):
    if not count:
        return []
    population = list((Counter(recipe) - Counter(exposed)).elements())
    if len(population) < count:
        population += rng.choices(list(recipe), weights=list(recipe.values()), k=count - len(population))
    return rng.sample(population, count)


def synthetic(ids, owner, zone, start):
    return [
        CardInstance(CARD_REGISTRY[cid], owner=owner, area=zone, iid=-(start + i))
        for i, cid in enumerate(ids)
    ]


class Journal(list):
    def __init__(self, current, history, notify):
        super().__init__(current)
        self.history = history
        self.notify = notify

    def append(self, entry):
        self.notify(entry)
        super().append(entry)


class PublicHistory:
    """Consume only public reveals and moves involving public zones before UI drains them."""

    def __init__(self):
        self.seen = defaultdict(dict)
        self.hand = defaultdict(dict)
        self.just_revealed = None

    def bind(self, engine):
        if isinstance(engine.public_reveals, Journal):
            return engine.public_reveals.history
        for row in engine.public_reveals:
            self.reveal(row)
        engine.public_reveals = Journal(engine.public_reveals, self, self.reveal)
        engine.zone_move_events = Journal(engine.zone_move_events, self, self.move)
        return self

    def reveal(self, entry):
        player, card, reason = entry
        self.seen[player.side][card.iid] = card.card.id
        if card.area is AreaType.HAND:
            self.hand[player.side][card.iid] = card.card.id
        self.just_revealed = card if reason == "deck_search" else None

    def move(self, row):
        card, origin, dest = row["card"], row["from"], row["to"]
        side = card.owner.side
        hidden = (AreaType.HAND, AreaType.DECK)
        if dest is AreaType.HAND and (origin not in hidden or card is self.just_revealed):
            self.hand[side][card.iid] = card.card.id
            self.seen[side][card.iid] = card.card.id
        if origin is AreaType.HAND:
            if dest in hidden:
                self.hand[side].clear()
            else:
                self.hand[side].pop(card.iid, None)
        if dest not in hidden:
            self.seen[side][card.iid] = card.card.id
        self.just_revealed = None


class VisibleSeatPolicy:
    """Keep private game objects outside the actor, even during lookahead."""

    def __init__(self, policy, priors, seed):
        self.policy = policy
        self.priors = priors
        self.seed = seed
        self.seat = None

    def bind_deck(self, seat, recipe, forces):
        if self.seat == seat:
            return
        self.seat = self.policy.seat = seat
        self.recipe = dict(sorted(recipe.items()))
        self.rng = random.Random(self.seed + 120 + seat * 17)
        self.history = PublicHistory()
        self.policy.intent = None
        self.policy.window = None
        # Free play has no declared format. Infer it from OUR starting list only.
        # Match copies first, break ties with Forces. Never inspect the rival's list.
        force_key = tuple(sorted(forces))

        def similarity(prior):
            exact = prior.by_forces.get(force_key, ())

            def overlap(row):
                return sum(min(n, self.recipe.get(k, 0)) for k, n in row.items())

            return (max(map(overlap, prior.recipes)), max(map(overlap, exact), default=0))

        self.prior = max(self.priors, key=similarity)
        self.last_evidence = None

    def __getattr__(self, name):
        if name != "choose" and not name.startswith("choose_"):
            raise AttributeError(name)
        if not hasattr(self.policy, name):
            raise AttributeError(name)

        def invoke(engine, *args, **kwargs):
            if self.seat is None:
                # Engine-only games have no GameSession deck binding. Reduce our
                # cards to unordered counts before passing anything to the actor.
                seat = engine._policies.index(self)
                me = engine.state.players[seat]
                zones = (me.hand, me.deck, me.base, me.field, me.trash, me.removed, me.resolving)
                counts = Counter(c.card.id for zone in zones for c in zone)
                self.bind_deck(seat, counts, [f.force.id for f in me.forces])
            with self.view(engine, name, args, kwargs) as (public_args, public_kw, redirect):
                # Binding a starting deck may select a different actor on the first call.
                result = getattr(self.policy, name)(engine, *public_args, **public_kw)
            if name == "choose_target":
                result = [redirect.get(id(option), option) for option in result]
            return result

        return invoke

    @contextmanager
    def view(self, engine, method, args=(), kwargs=None):
        from zz.web.session import GameSession

        args = list(args)
        kwargs = dict(kwargs or {})
        me, them = engine.state.players[self.seat], engine.state.players[1 - self.seat]
        root_legal = list(engine.legal_actions()) if method == "choose" else None
        self.history = self.history.bind(engine)
        self.history.just_revealed = None
        options = args[3] if method == "choose_target" and len(args) > 3 else kwargs.get("eligible", [])
        kind = (args[0] if args else kwargs.get("kind")) if method == "choose_target" else None
        if not isinstance(me.deck, ObservedLibrary):
            me.deck = ObservedLibrary(me.deck)
        window = GameSession._revealed_cards_for_effect(None, me, kind) if kind else []
        if window:
            me.deck.remember(window)
        known = dict(me.deck.known)
        own_eligible = [
            c
            for c in options
            if isinstance(c, CardInstance) and c.owner is me and c.area is AreaType.DECK
        ]
        rng = random.Random(self.rng.getrandbits(128))

        def visible(p):
            return {c.iid: c.card.id for c in (*p.field, *p.base, *p.trash, *p.removed, *p.resolving)}

        my_exposed = visible(me)
        for c in [*me.hand, *known.values(), *own_eligible]:
            my_exposed[c.iid] = c.card.id
        free = [c for c in own_eligible if c not in known.values()]
        unknown_count = len(me.deck) - len(known) - len(free)
        own_unknown = synthetic(
            unknowns(self.recipe, my_exposed.values(), unknown_count, rng), me, AreaType.DECK, 10000
        )
        own_unknown.extend(free)
        rng.shuffle(own_unknown)
        remaining = iter(own_unknown)
        my_library = [known[i] if i in known else next(remaining) for i in range(len(me.deck))]
        their_exposed = {**self.history.seen[them.side], **visible(them)}
        for owner, card, reason in engine.public_reveals:
            if owner is them:
                their_exposed[card.iid] = card.card.id
        forces = tuple(sorted(f.force.id for f in them.forces))
        evidence = forces, tuple(sorted(Counter(their_exposed.values()).items()))
        if evidence != self.last_evidence:
            self.compatible_recipes = self.prior.compatible(*evidence)
            self.last_evidence = evidence
        recipe = rng.choice(self.compatible_recipes)
        hand_n = len(them.hand)
        known_hand = list(self.history.hand[them.side].values())
        if len(known_hand) > hand_n:
            # A concealed hand change need not disclose which known copy moved.
            self.history.hand[them.side].clear()
            known_hand = []
        missing_hand = hand_n - len(known_hand)
        ids = unknowns(recipe, [*visible(them).values(), *known_hand], len(them.deck) + missing_hand, rng)
        hand_ids = known_hand + ids[:missing_hand]
        rng.shuffle(hand_ids)
        their_hand = synthetic(hand_ids, them, AreaType.HAND, 20000)
        their_deck = synthetic(ids[missing_hand:], them, AreaType.DECK, 30000)
        redirect = {}
        if options:
            masked = []
            pools = {AreaType.HAND: iter(their_hand), AreaType.DECK: iter(their_deck)}
            for c in options:
                if isinstance(c, CardInstance) and c.owner is them and c.area in pools:
                    fake = next(pools[c.area])
                    redirect[id(fake)] = c
                    masked.append(fake)
                else:
                    masked.append(c)
            if own_eligible and not window:
                # A full-library search exposes eligible copies but not their actual order.
                rng.shuffle(masked)
            if len(args) > 3:
                args[3] = masked
            else:
                kwargs["eligible"] = masked
        saved = []

        def replace(obj, key, value):
            saved.append((obj, key, getattr(obj, key)))
            setattr(obj, key, value)

        try:
            if root_legal is not None:
                identity = id(engine)
                original = vars(engine).get("legal_actions")

                def legal(root):
                    return list(root_legal) if id(root) == identity else type(root).legal_actions(root)

                engine.legal_actions = MethodType(legal, engine)
            replace(me, "deck", my_library)
            replace(them, "deck", their_deck)
            replace(them, "hand", their_hand)
            replace(me, "profile", {})
            replace(them, "profile", {})
            replace(engine, "rng", random.Random(rng.getrandbits(128)))
            # Cloned simulations have public, independent rollout policies. Do not clone
            # another seat's checkpoint trace, private recipe, private RNG or UI callbacks.
            search_policies = [GreedyLegalPolicy(random.Random(rng.getrandbits(128))) for _ in range(2)]
            replace(engine, "_policies", search_policies)
            for key in (
                "public_reveals",
                "visual_events",
                "effect_events",
                "zone_move_events",
                "destroy_events",
            ):
                replace(engine, key, [])
            for key in ("defer_trigger_choice", "defer_source_effect_choice"):
                replace(engine, key, None)
            for key in ("defer_force_base_choice", "defer_blessing_base_choice"):
                replace(engine, key, lambda player: False)
            replace(engine, "standby_resolution_pending", lambda: False)
            yield args, kwargs, redirect
        finally:
            for obj, key, orig in reversed(saved):
                setattr(obj, key, orig)
            if root_legal is not None:
                if original is None:
                    del engine.legal_actions
                else:
                    engine.legal_actions = original


class Curve2Policy(VisibleSeatPolicy):
    def for_seed(self, seed):
        """Templates share immutable weights, never RNGs, histories or a search copy."""
        actor = type(self.policy)(self.policy.weights, seed)
        actor.configure(self.policy.cfg)
        return Curve2Policy(actor, self.priors, seed)
