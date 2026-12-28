import random
from dataclasses import replace

import pytest

import zz.decks  # Populate the registered card sets used by real matches.
from zz.ai import PassOnlyPolicy
from zz.cards import CARD_REGISTRY
from zz.effects import EffectSpec, EffectTiming
from zz.engine import BASE_CAP, Engine, IllegalActionError
from zz.enums import AreaType, Side, Step
from zz.model import CardInstance, Context, GameState, Player


class ReplaceNewest(PassOnlyPolicy):
    def __init__(self):
        super().__init__()
        self.offers = []

    def choose_target(self, engine, kind, min_n, max_n, eligible):
        if kind != "ally_base":
            return super().choose_target(engine, kind, min_n, max_n, eligible)
        self.offers.append((min_n, max_n, [card.iid for card in eligible]))
        return eligible[-max_n:]


def board(count):
    player, owner = Player("P1", Side.P1), Player("P2", Side.P2)
    engine = Engine(GameState([player, owner], step=Step.MAIN, turn=2), random.Random(9))
    chooser = ReplaceNewest()
    engine.set_policies(PassOnlyPolicy(), chooser)
    owner.base = [CardInstance(CARD_REGISTRY["red_01_00_04_00"], owner, iid=i + 1, area=AreaType.BASE)
                  for i in range(count)]
    owner.field = [CardInstance(CARD_REGISTRY[card], owner, iid=20 + i, area=AreaType.FIELD)
                   for i, card in enumerate(("colorless_01_02_02r_00", "red_01_00_04_00"))]
    return engine, player, owner, chooser


def cast(engine, player, card=None):
    source = CardInstance(card or CARD_REGISTRY["blue_03_02_04_01"], player, iid=30, area=AreaType.HAND)
    player.hand.append(source)
    player.flags.add("turn:pc04_next_blue_arcana_magic_zero_cost")
    engine.play_card(source)
    return source


@pytest.mark.parametrize("count", [8, 9, 10])
@pytest.mark.parametrize("arcana", [True, False])
def test_multi_move_selects_replacements_only_from_original_base(count, arcana):
    engine, player, owner, chooser = board(count)
    targets = list(owner.field)
    original = [card.iid for card in owner.base]
    if arcana:
        source = cast(engine, player)
        assert source in player.removed
        assert any(c.card.id == "blue_05_02_04_00" for c in player.hand)
    else:
        source = CardInstance(CARD_REGISTRY["blue_07_02_01_00"], player, iid=30, area=AreaType.FIELD)
        player.field.append(source)
        engine._resolve_source_effects(source, EffectTiming.ON_SUMMON, Context(controller=player, source=source))
        engine.triggers.resolve_all()
    n = count + 2 - BASE_CAP
    assert chooser.offers == ([(n, n, original)] if n else [])
    assert [c.iid for c in owner.base] == original[:count - n] + [20, 21]
    assert all(c.area is AreaType.BASE and c.rested for c in targets)


def test_mappirat_enters_rested_even_during_an_unfinished_effect():
    engine, player, owner, _ = board(8)
    mouse = owner.field[0]

    def move(source, *_):
        engine.move_target_to_base_asking_owner(mouse, rested=False, source=source)
        assert mouse in owner.base and mouse.rested
        engine._eject_base_card(owner, mouse, reason="replacement")

    # Running the movement inside the cast frame delays the normal trigger queue.
    magic = replace(CARD_REGISTRY["blue_03_02_04_01"], effects=[EffectSpec(EffectTiming.ON_CAST_MAGIC, move)])
    cast(engine, player, magic)
    assert mouse in owner.trash and not mouse.rested


def test_duplicate_replacement_is_rejected_before_removing_any_mana():
    engine, player, owner, chooser = board(10)
    original = list(owner.base)
    chooser.choose_target = lambda *args: [original[0], original[0]]
    with pytest.raises(IllegalActionError, match="distinct replacements"):
        cast(engine, player)
    assert owner.base == original
    assert [c.iid for c in owner.field] == [20, 21]


def test_token_only_reserves_space_for_its_attached_blessing():
    engine, player, owner, chooser = board(10)
    mouse, token = owner.field
    token.card = replace(token.card, is_token=True)
    mana = CardInstance(CARD_REGISTRY["blue_00_01_02r_00"], owner, iid=40, area=AreaType.BLESSING)
    token.blessings.append(mana)
    cast(engine, player)
    assert chooser.offers == [(2, 2, list(range(1, 11)))]
    assert token.area is AreaType.REMOVED and token not in owner.trash
    assert mouse in owner.base and mana in owner.base and mana.rested
    assert len(owner.base) == BASE_CAP


def test_interactive_spell_keeps_both_arrivals_out_of_replacement_prompt():
    from tests.test_pc03_live_regressions import add, setup_game

    session, engine, player, owner = setup_game()
    originals = [add(engine, owner, CARD_REGISTRY["red_01_00_04_00"], AreaType.BASE)
                 for _ in range(BASE_CAP)]
    mice = [add(engine, owner, CARD_REGISTRY["colorless_01_02_02r_00"]) for _ in range(2)]
    source = add(engine, player, CARD_REGISTRY["blue_03_02_04_01"], AreaType.HAND)
    player.flags.add("turn:pc04_next_blue_arcana_magic_zero_cost")
    engine.play_card(source)

    def select(cards):
        prompt = session.prompt
        ids = [option["id"] for option in prompt["options"] if option.get("cardIid") in {c.iid for c in cards}]
        assert len(ids) == len(cards)
        result = session.choose(prompt["id"], ids[0], {"selectedOptionIds": ids})
        assert result["error"] is None

    select(mice)
    prompt = session.prompt
    assert prompt["choiceKind"] == "ally_base" and prompt["playerSide"] == owner.side.name
    assert prompt["requiredTargetCount"] == 2
    assert {o["cardIid"] for o in prompt["options"]} == {c.iid for c in originals}
    select(originals[-2:])
    assert len(owner.base) == BASE_CAP
    assert all(mouse in owner.base and mouse.rested for mouse in mice)
