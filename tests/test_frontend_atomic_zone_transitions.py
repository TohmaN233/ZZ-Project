"""Replay the actual browser state/animation functions, with deterministic timers."""
from pathlib import Path
import json
import re
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
APP_SOURCE = (ROOT / "zz/web/static/app.js").read_text(encoding="utf-8")


def _source(name):
    # Function boundaries include async functions; do not substitute replay logic.
    match = re.search(rf"^(?:async )?function {name}\(", APP_SOURCE, re.MULTILINE)
    assert match, name
    end = re.search(r"^(?:async )?function \w+\(", APP_SOURCE[match.end():], re.MULTILINE)
    return APP_SOURCE[match.start():match.end() + end.start()] if end else APP_SOURCE[match.start():]


FUNCTIONS = [
    "shouldHoldStateForAnimationEvents", "cloneVisualState", "playerBySideFromState",
    "preservePreSettlementLifeTotals", "pendingVisualEvents", "animationEventNeedsHeldState",
    "animationEventSettlesVisualState", "zoneMoveSourceKey", "rememberZoneMoveSource",
    "promptWaitsForVisualSetup", "animationEventBlocksPrompt", "promptBlockedByAnimation",
    "pendingVisualStateStillNeeded", "commitPendingVisualStateIfSettled", "deckVisualTier",
    "playerAreaCards", "playerAreaCardsFromState", "pendingVisualCard", "refreshPlayerZoneCounts",
    "removeVisualCardFromArea", "addVisualCardToArea", "rememberDestroySource",
    "settleDestroyVisualState", "isRefreshVisualEvent", "settleRefreshVisualState",
    "settleDamageVisualState", "settleBlockVisualState",
    "settleHealVisualState", "settleZoneMoveVisualState", "settleDrawVisualState", "settleCardFaceChangeVisualState",
    "settleFinishedAnimationEvent", "stagePendingVisualStateForEffect", "commitPendingVisualState",
    "stageDuelState", "api", "rawActivePrompt", "activePrompt", "players", "cardsFor",
    "findPlayerBySide", "findCardByIid", "enqueueAnimationEvents", "animationEventDuration",
    "showNextAnimationEvent", "isActiveZoneMoveSourceCard", "isActiveTransformSourceCard", "renderHandFan", "renderBaseLane",
    "boardAnchorKey", "boardAnchorCssName", "boardSideForEventSide", "boardAnchorForZone", "cardAreaAnchorFallback",
    "boardAnchorForCardInState", "boardAnchorForCard", "boardAnchorStyle", "renderBoardAnchoredZoneMove",
    "renderBoardEventCard", "renderBoardAnchoredFaceChange",
]


HARNESS = r"""
const assert = require('node:assert/strict');
let state = null, pendingVisualState = null, visualStateStaged = false;
let animationEventQueue = [], activeAnimationEvent = null, animationOverlayTimer = null;
let activeAnimationSourceAnchor = null;
let stagedDuelStateQueue = [], hiddenZoneMoveSourceKeys = new Set();
let replayReadonlyMode = false, pendingChoicePromptId = null;
const AI_AUTO_VISUAL_POLL_MS = 1;
let snapshots = [], sounds = [], timers = new Map(), nextTimer = 1;
function setTimeout(fn) { const id = nextTimer++; timers.set(id, fn); return id; }
function clearTimeout(id) { timers.delete(id); }
function tick() { const entry = timers.entries().next().value; assert.ok(entry, 'animation timer'); timers.delete(entry[0]); entry[1](); check(); }
function drain() { for (let i = 0; timers.size; i++) { assert.ok(i < 50); tick(); } }
function syncUiStateFromCurrentState() {}
function activatePublicRevealIfIdle() {}
function enqueuePublicReveals() {}
function scheduleAutoStep() {}
function hasBlockingAutoVisuals() { return !!(activeAnimationEvent || animationEventQueue.length || pendingVisualState || stagedDuelStateQueue.length); }
function playBattleSfx(event) { sounds.push(event.type); }
function render() { check(); snapshots.push(structuredClone(state)); }
function t(key, params) { return params ? `${key}:${JSON.stringify(params)}` : key; }
function esc(value) { return String(value); }
let app = {querySelector() {return null;}};
function localizedCardAssetUrl() { return ''; }
function cardTitle(card) { return String(card.iid); }
function optionForCard() { return null; }
function colorPips() { return ''; }
function renderZone(title, meta, cards) { return meta + cards; }
function renderRow(cards) { return cards.map(card => renderCard(card)).join(''); }
function renderCard(card) { return `<i data-iid="${card.iid}" class="${isActiveZoneMoveSourceCard(card) ? 'hidden' : ''}"></i>`; }
function check() {
  if (!state) return;
  const ids = [];
  for (const player of players()) {
    assert.ok(player.hand.length <= 10, `hand overflow ${player.hand.length}`);
    assert.ok(player.base.length <= 10, `base overflow ${player.base.length}`);
    assert.ok(player.field.length <= 5, `field overflow ${player.field.length}`);
    assert.equal(player.handCount, player.hand.length);
    assert.equal(player.baseSummary.total, player.base.length);
    for (const area of ['hand', 'base', 'field', 'trash']) {
      for (const card of player[area]) {
        if (card.iid != null) ids.push(card.iid);
        else assert.equal(card.faceDown, true, 'only hidden cards can omit identity');
        assert.equal(card.area, area, `card ${card.iid} area`);
      }
    }
    const hand = renderHandFan(player, 'bottom');
    assert.equal((hand.match(/class="hand-slot"/g) || []).length, player.hand.length);
    for (const card of player.hand) {
      if (card.iid != null && activeAnimationEvent?.type === 'zone_move' && activeAnimationEvent.fromArea === 'hand' && activeAnimationEvent.card.iid === card.iid) continue;
      assert.ok(!isActiveZoneMoveSourceCard(card), 'no stale hidden source after re-entry');
    }
  }
  assert.equal(new Set(ids).size, ids.length, 'duplicate card instance');
}
function card(iid, area = 'hand', side = 'P1') { return {iid, area, ownerSide: side, manaColor: 'BLUE', rested: false}; }
function player(side, hand = [], base = [], field = [], trash = []) {
  const value = {side, hand, base, field, trash, deckCount: 30, life: 10, forces: []};
  refreshPlayerZoneCounts(value); return value;
}
function dto(human, events = [], prompt = null, opponent = player('P2')) {
  return {players: {human, opponent}, humanSide: 'P1', prompt, animationEvents: events};
}
function move(value, fromArea, toArea, side = 'P1') { return {type: 'zone_move', side, fromArea, toArea, card: {...value, area: toArea}}; }
function draw(cards) { return {type: 'draw', side: 'P1', count: cards.length, cards}; }
"""


def _run(script):
    functions = "\n".join(_source(name) for name in FUNCTIONS)
    # New common helpers are included when present, keeping the original test red-capable.
    for name in ("startAnimationEventVisualState", "stageNextDuelState", "captureBoardAnimationSourceAnchor"):
        if re.search(rf"^function {name}\(", APP_SOURCE, re.MULTILINE):
            functions += "\n" + _source(name)
    result = subprocess.run(["node"], input=HARNESS + functions + script, cwd=ROOT, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_attack_shows_rested_attacker_until_its_refresh_event():
    _run(r"""
const attacker = card(1, 'field');
state = dto(player('P1', [], [], [attacker]));
stageDuelState(dto(player('P1', [], [], [{...attacker}]), [
  {type: 'attack', side: 'P1', attackerIid: 1},
  {type: 'effect', side: 'P1', card: attacker},
  {type: 'refresh', side: 'P1', cards: [attacker]},
]));
assert.equal(activeAnimationEvent.type, 'attack');
assert.equal(findCardByIid(1).rested, true);
tick();
assert.equal(activeAnimationEvent.type, 'effect');
assert.equal(findCardByIid(1).rested, true);
tick();
assert.equal(activeAnimationEvent.type, 'refresh');
assert.equal(findCardByIid(1).rested, false);
drain();
""")


def test_blessing_details_use_host_bonus_matched_by_source_instance():
    _run(_source("renderBlessingDetails") + r"""
function cardEffectText() { return ''; }
const core = {iid: 1, bp: 0, dp: 0};
const other = {iid: 2, bp: 0, dp: 0};
const html = renderBlessingDetails([core, other], [
  {kind: 'blessing_stats', sourceCardIid: 2, bpDelta: 100, dpDelta: 1},
  {kind: 'blessing_stats', sourceCardIid: 1, bpDelta: 300, dpDelta: 0},
]);
assert.match(html, /BP \+300 \/ DP \+0[\s\S]*BP \+100 \/ DP \+1/);
assert.doesNotMatch(renderBlessingDetails([core], []), /BP \+0 \/ DP \+0/);
""")


def test_source_leaves_area_and_count_when_its_flight_starts():
    _run(r"""
const old = card(1), next = card(1, 'base');
const originalDto = dto(player('P1', [old]));
state = originalDto;
const before = structuredClone(state);
stageDuelState(dto(player('P1', [], [next]), [move(old, 'hand', 'base')]));
check();
assert.equal(state.players.human.handCount, 0, 'departed card still counted during flight');
assert.equal(state.players.human.baseSummary.total, 0);
assert.deepEqual(originalDto, before, 'server snapshot must stay immutable');
drain();
assert.deepEqual(state.players.human.base.map(c => c.iid), [1]);
""")


def test_evolution_holds_old_face_then_replaces_it_and_uses_card_color():
    _run(r"""
const before = {...card(8, 'field'), cardId: 'lv1', manaColor: 'RED'};
const after = {...before, cardId: 'lv2'};
const event = {type: 'evolution', side: 'P1', cards: [{area: 'field', before, after}]};
state = dto(player('P1', [], [], [before]));
stageDuelState(dto(player('P1', [], [], [after]), [event]));
assert.equal(state.players.human.field[0].cardId, 'lv1');
assert.match(renderBoardAnchoredFaceChange(event), /tone-red/);
assert.match(renderBoardAnchoredFaceChange(event), /EVOLVE/);
drain();
assert.equal(state.players.human.field[0].cardId, 'lv2');
""")


def test_new_response_waits_for_prior_animation_snapshot_boundary():
    _run(r"""
const old = card(1), mana = card(1, 'base'), incoming = card(2);
state = dto(player('P1', [old]));
stageDuelState(dto(player('P1', [], [mana]), [move(old, 'hand', 'base')]));
stageDuelState(dto(player('P1', [incoming], [mana]), [draw([incoming])]));
check();
assert.equal(activeAnimationEvent.type, 'zone_move');
tick();
assert.equal(activeAnimationEvent.type, 'draw');
check();
assert.deepEqual(state.players.human.base.map(c => c.iid), [1]);
assert.deepEqual(state.players.human.hand, [], 'future response published before draw');
drain();
assert.deepEqual(state.players.human.hand.map(c => c.iid), [2]);
assert.deepEqual(sounds, ['zone_move', 'draw']);
""")


def test_api_does_not_commit_final_snapshot_while_old_events_are_live():
    _run(r"""
(async () => {
  const old = card(1), mana = card(1, 'base'), incoming = card(2);
  state = dto(player('P1', [old]));
  stageDuelState(dto(player('P1', [], [mana]), [move(old, 'hand', 'base')]));
  const ZZApiResponse = dto(player('P1', [incoming], [mana]), [draw([incoming])]);
  globalThis.ZZApi = {request: async () => ({state: ZZApiResponse})};
  await api('/api/state');
  assert.equal(state.players.human.base.length, 0, 'api published old final state during flight');
  drain(); check();
})().catch(error => { console.error(error); process.exitCode = 1; });
""")


def test_draw_two_finishes_before_discard_prompt_opens():
    _run(r"""
const source = card(1), first = card(2), second = card(3);
state = dto(player('P1', [source]), [], {id: 1, kind: 'main_action'});
const prompt = {id: 2, kind: 'effect_target', choiceKind: 'hand_card', minTargets: 2, maxTargets: 2};
stageDuelState(dto(player('P1', [first, second], [], [card(1, 'field')]), [
  move(source, 'hand', 'field'), {type:'effect', side:'P1', card: card(1, 'field')}, draw([first, second])
], prompt));
assert.equal(activePrompt(), null, 'stale main action cannot be usable during transition');
tick(); assert.equal(activeAnimationEvent.type, 'effect'); assert.equal(activePrompt(), null);
tick(); assert.equal(activeAnimationEvent.type, 'draw'); assert.equal(activePrompt(), null);
assert.equal(state.players.human.hand.length, 0);
tick(); assert.equal(activePrompt().id, 2);
assert.deepEqual(state.players.human.hand.map(c => c.iid), [2, 3]);
""")


def test_summon_token_replacement_prompt_waits_for_real_effect_announcement():
    from zz.cards import CARD_REGISTRY
    from zz.enums import AreaType, CardType, Color, Step
    from zz.model import Card, CardInstance
    from zz.web.session import GameSession

    session = GameSession(seed=19, mode="god")
    session._clear_prompt()
    engine = session.engine
    owner = engine.state.players[0]
    engine.state.step = Step.MAIN
    for player in engine.state.players:
        player.field.clear()
        player.base.clear()
        player.hand.clear()
    def add(card, area):
        instance = CardInstance(card, owner, iid=engine.state.allocate_iid(), area=area)
        getattr(owner, area.value).append(instance)
        return instance
    source = add(CARD_REGISTRY["red_04_01_03_00"], AreaType.HAND)
    for index in range(4):
        add(Card(f"ally-{index}", "ally", "ally", CardType.F_MINION, bp=500), AreaType.FIELD)
    for _ in range(5):
        add(Card("red-mana", "red-mana", "red-mana", CardType.B_MINION, mana_color=Color.RED), AreaType.BASE)
    session._prompt_main_action()
    before = session.state_dto()
    play = next(option for option in session.prompt["options"] if option.get("kind") == "play_card" and option.get("iid") == source.iid)
    after = session.choose(session.prompt["id"], play["id"], {"paymentBaseIids": play["paymentDefaultIids"]})
    assert after["prompt"]["choiceKind"] == "ally_minion"
    _run("const packet = " + json.dumps([before, after], ensure_ascii=True) + r""";
state = packet[0];
stageDuelState(packet[1]);
let sawEffect = false;
while (activeAnimationEvent || animationEventQueue.length) {
  assert.equal(activePrompt(), null, 'replacement cannot open during summon or effect announcement');
  if (activeAnimationEvent?.type === 'effect') sawEffect = true;
  tick();
}
assert.ok(sawEffect, 'summon effect was announced');
assert.equal(activePrompt().id, packet[1].prompt.id);
""")


@pytest.mark.parametrize("area", ["base", "field"])
def test_full_area_replacement_never_renders_extra_card(area):
    cap = 10 if area == "base" else 5
    _run(f"""
const area = {area!r}, originals = Array.from({{length: {cap}}}, (_, index) => card(index + 1, area));
const incoming = card(100), outgoing = originals[0];
const current = player('P1', [incoming]); current[area] = originals; refreshPlayerZoneCounts(current);
state = dto(current);
const next = player('P1', [], [], [], [card(outgoing.iid, 'trash')]);
next[area] = [...originals.slice(1), card(100, area)]; refreshPlayerZoneCounts(next);
stageDuelState(dto(next, [move(outgoing, area, 'trash'), move(incoming, 'hand', area)]));
check(); drain(); check();
assert.equal(state.players.human[area].length, {cap});
assert.equal(state.players.human.trash[0].iid, outgoing.iid);
""")


def test_full_hand_mulligan_draw_and_remove_keep_counts_and_reentered_card_visible():
    _run(r"""
const originals = Array.from({length: 10}, (_, index) => card(index + 1));
state = dto(player('P1', originals));
// The same instance can be drawn again after it returns to the shuffled deck.
const next = player('P1', [...originals.slice(2), card(1), card(11)]);
const events = [move(originals[0], 'hand', 'deck'), move(originals[1], 'hand', 'deck'), draw([card(1), card(11)])];
stageDuelState(dto(next, events)); check(); drain(); check();
assert.equal(state.players.human.handCount, 10);
const after = player('P1', next.hand.filter(c => c.iid !== 1), [], [], [card(1, 'trash')]);
stageDuelState(dto(after, [move(card(1), 'hand', 'trash')]));
assert.equal(state.players.human.handCount, 9); drain(); check();
""")


def test_control_transfer_removes_card_from_actual_source_player():
    _run(r"""
const source = card(1, 'field', 'P2'), target = card(1, 'field', 'P1');
state = dto(player('P1'), [], null, player('P2', [], [], [source]));
stageDuelState(dto(player('P1', [], [], [target]), [move(target, 'field', 'field')], null, player('P2')));
check(); drain(); check();
assert.equal(state.players.opponent.field.length, 0);
assert.equal(state.players.human.field[0].ownerSide, 'P1');
""")


def test_three_fast_api_responses_cannot_replay_draws_onto_a_future_full_hand():
    _run(r"""
(async () => {
  const originals = Array.from({length: 8}, (_, index) => card(index + 1));
  state = dto(player('P1', originals));
  const first = [card(9), card(10)], second = [card(11), card(12)];
  const afterFirst = player('P1', [...originals, ...first]); afterFirst.deckCount = 28;
  stageDuelState(dto(afterFirst, [draw(first)]));
  const afterDiscard = player('P1', originals, [], [], first.map(c => card(c.iid, 'trash')));
  afterDiscard.deckCount = 28;
  globalThis.ZZApi = {request: async () => ({state: dto(afterDiscard, first.map(c => move(c, 'hand', 'trash')))})};
  await api('/api/choose');
  const afterSecond = player('P1', [...originals, ...second], [], [], afterDiscard.trash);
  afterSecond.deckCount = 26;
  ZZApi.request = async () => ({state: dto(afterSecond, [draw(second)])});
  await api('/api/state');
  ZZApi.request = async () => ({state: dto(afterSecond, [{type: 'effect', side: 'P1', card: second[0]}])});
  await api('/api/state');
  // Old implementation replays draw(9,10) against the full future hand(1..8,11,12).
  drain(); check();
  assert.deepEqual(state.players.human.hand.map(c => c.iid), [...originals, ...second].map(c => c.iid));
  assert.equal(state.players.human.deckCount, 26);
  assert.deepEqual(sounds, ['draw', 'zone_move', 'zone_move', 'draw', 'effect']);
})().catch(error => { console.error(error); process.exitCode = 1; });
""")


def test_three_fast_api_responses_cannot_replay_mana_entry_onto_a_future_full_base():
    _run(r"""
(async () => {
  const originals = Array.from({length: 10}, (_, index) => card(index + 1, 'base'));
  const first = card(11), second = card(12);
  state = dto(player('P1', [first, second], originals));
  const afterFirst = player('P1', [second], [...originals.slice(1), card(11, 'base')], [], [card(1, 'trash')]);
  stageDuelState(dto(afterFirst, [move(originals[0], 'base', 'trash'), move(first, 'hand', 'base')]));
  const afterReturn = player('P1', [second, first], originals.slice(1), [], afterFirst.trash);
  globalThis.ZZApi = {request: async () => ({state: dto(afterReturn, [move(card(11, 'base'), 'base', 'hand')])})};
  await api('/api/choose');
  const afterSecond = player('P1', [first], [...originals.slice(1), card(12, 'base')], [], afterFirst.trash);
  ZZApi.request = async () => ({state: dto(afterSecond, [move(second, 'hand', 'base')])});
  await api('/api/state');
  ZZApi.request = async () => ({state: dto(afterSecond, [{type: 'effect', side: 'P1', card: second}])});
  await api('/api/state');
  drain(); check();
  assert.equal(state.players.human.baseSummary.total, 10);
  assert.deepEqual(state.players.human.hand.map(c => c.iid), [11]);
})().catch(error => { console.error(error); process.exitCode = 1; });
""")


def test_same_instance_can_leave_and_reenter_hand_before_later_effect_animation():
    _run(r"""
const original = card(1), incoming = card(2);
state = dto(player('P1', [original]));
stageDuelState(dto(player('P1', [original, incoming]), [
  move(original, 'hand', 'deck'), draw([original, incoming]), {type: 'effect', side: 'P1', card: original}
]));
tick(); tick();
assert.equal(activeAnimationEvent.type, 'effect');
check();
assert.ok(!isActiveZoneMoveSourceCard(state.players.human.hand[0]));
drain();
""")


def test_response_without_events_is_also_delivered_after_active_batch():
    _run(r"""
state = dto(player('P1'));
const incoming = card(1);
stageDuelState(dto(player('P1', [incoming]), [draw([incoming])]));
const noEvents = dto(player('P1', [incoming]), [], {id: 3, kind: 'main_action'});
noEvents.players.human.life = 7;
stageDuelState(noEvents);
assert.equal(state.players.human.life, 10);
assert.equal(activePrompt(), null);
drain(); assert.equal(state.players.human.life, 7); assert.equal(activePrompt().id, 3);
""")


def test_real_griphone_session_draws_then_opens_discard_and_replays_discards():
    from tools.run_semantic_scenario import ScenarioRunner

    runner = ScenarioRunner(ROOT / "tests/semantic_scenarios/pc02r/white_07_02_02r_00-positive.json", ROOT)
    for call in runner.spec["setup"]:
        response = runner._apply_setup(call)
        runner._apply_captures(response, call)
    before = runner.state
    summon = runner._run_action(runner.spec["actions"][0])["state"]
    discard = runner._run_action(runner.spec["actions"][1])["state"]
    assert summon["prompt"]["kind"] == "effect_target"
    assert sum(event.get("count", 0) for event in summon["animationEvents"] if event["type"] == "draw") == 2
    _run("const packet = " + json.dumps([before, summon, discard], ensure_ascii=True) + r""";
state = packet[0];
stageDuelState(packet[1]);
assert.equal(activePrompt(), null);
while (activeAnimationEvent || animationEventQueue.length) {
  assert.equal(activePrompt(), null, 'discard must wait for the actual draw animations');
  tick();
}
assert.equal(activePrompt().id, packet[1].prompt.id);
assert.ok(sounds.includes('draw'));
assert.deepEqual(state.players.human.hand, packet[1].players.human.hand);
stageDuelState(packet[2]);
check(); drain(); check();
assert.deepEqual(state.players.human.hand, packet[2].players.human.hand);
assert.deepEqual(state.players.human.trash, packet[2].players.human.trash);
""")


def test_new_public_restriction_kinds_have_all_three_language_labels():
    start = APP_SOURCE.index("const ACTIVE_EFFECT_COPY = {")
    end = APP_SOURCE.index("\nconst KEYWORD_COPY", start)
    copy = APP_SOURCE[start:end]
    script = "const assert = require('node:assert/strict');\n" + copy + _source("activeEffectKindLabel") + r"""
let language = 'zh';
function currentLanguage() { return language; }
for (const lang of ['zh', 'ja', 'en']) {
  language = lang;
  for (const kind of ['cannot_attack_player', 'cannot_move']) {
    assert.ok(ACTIVE_EFFECT_COPY[lang][kind]);
    assert.equal(activeEffectKindLabel(kind), ACTIVE_EFFECT_COPY[lang][kind]);
  }
}
"""
    result = subprocess.run(["node"], input=script, cwd=ROOT, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_real_platoona_full_hand_discards_before_draw_and_never_overflows():
    from tests.test_public_base_rules import lab, choose_kind
    from zz.web.debug_tools import add_debug_card_to_zone, setup_debug_fixed_board

    session, owner = lab("colorless_03_02_02r_03")
    source = owner.hand[0]
    for _ in range(9):
        add_debug_card_to_zone(session, "red_02_02_02r_00", side="P1", zone="hand")
        add_debug_card_to_zone(session, "yellow_02_02_02r_00", side="P1", zone="deck")
    setup_debug_fixed_board(session, active_side="P1", control_both=True, preserve_board=True, step="main")
    before = session.state_dto()
    selection = choose_kind(session, "play_card", iid=source.iid)
    choices = [o["id"] for o in session.prompt["options"] if "cardIid" in o]
    assert len(choices) == 9
    after = session.choose(session.prompt["id"], choices[0], {"selectedOptionIds": choices})
    assert after["error"] is None
    transitions = [event for event in after["animationEvents"] if event["type"] in {"draw", "zone_move"}]
    first_draw = next(i for i, event in enumerate(transitions) if event["type"] == "draw")
    assert first_draw == 9
    assert all(e["fromArea"] == "hand" and e["toArea"] == "trash" for e in transitions[:first_draw])
    _run("const packet = " + json.dumps([before, selection, after], ensure_ascii=True) + r""";
state = packet[0];
stageDuelState(packet[1]); drain(); check();
assert.equal(state.players.human.hand.length, 9);
stageDuelState(packet[2]); check(); drain(); check();
assert.deepEqual(state.players.human.hand, packet[2].players.human.hand);
assert.deepEqual(state.players.human.trash, packet[2].players.human.trash);
assert.equal(state.players.human.hand.length, 9);
""")


@pytest.mark.parametrize("viewer", [None, "player_1", "player_2"])
@pytest.mark.parametrize("counts", [(0, 0), (0, 3), (3, 0), (9, 10)])
def test_real_enrico_both_hands_land_in_trash_before_any_draw(viewer, counts):
    from tests.test_enrico_hand_reset import enrico_session
    from tests.test_public_base_rules import choose_kind
    from zz.multiplayer.views import build_player_view

    session, source, originals = enrico_session(*counts)
    before = session.state_dto()
    if viewer:
        before = build_player_view(session, player_id=viewer, revision=0, state_hash="before")
    after = choose_kind(session, "play_card", iid=source.iid)
    assert after["error"] is None
    if viewer:
        after = build_player_view(session, player_id=viewer, revision=1, state_hash="after",
                                  animation_events=after["animationEvents"])
    _run("const packet = " + json.dumps([before, after, originals], ensure_ascii=True) + r""";
state = packet[0]; stageDuelState(packet[1]); check();
while (activeAnimationEvent || animationEventQueue.length) {
  if (activeAnimationEvent?.type === 'draw') {
    for (const player of players()) {
      const originalIds = packet[2][player.side];
      assert.ok(player.hand.every(card => !originalIds.includes(card.iid)), 'old hand still present at draw');
      assert.deepEqual(player.trash.map(card => card.iid), originalIds, 'all old hands must land in Trash before any draw');
    }
  }
  tick();
}
check();
assert.deepEqual(state, packet[1]);
assert.equal(state.players.human.handCount, 5);
assert.equal(state.players.opponent.handCount, 5);
for (const snapshot of snapshots) {
  for (const player of [snapshot.players.human, snapshot.players.opponent]) {
    const finalPlayer = [packet[1].players.human, packet[1].players.opponent].find(owner => owner.side === player.side);
    const newIds = finalPlayer.hand.filter(card => card.iid != null).map(card => card.iid);
    const hasNewCards = player.hand.some(card => newIds.includes(card.iid));
    if (hasNewCards) {
      for (const owner of [snapshot.players.human, snapshot.players.opponent]) {
        assert.deepEqual(owner.trash.map(card => card.iid), packet[2][owner.side]);
      }
    }
  }
  if (packet[1].mode === 'multiplayer') {
    for (const card of snapshot.players.opponent.hand) {
      assert.equal(card.faceDown, true);
      assert.equal(card.iid, undefined);
      assert.equal(card.cardId, undefined);
    }
  }
}
""")


def test_real_enrico_full_hands_never_render_over_capacity():
    from tests.test_enrico_hand_reset import enrico_session
    from tests.test_public_base_rules import choose_kind

    session, source, _ = enrico_session(9, 10)
    before = session.state_dto()
    after = choose_kind(session, "play_card", iid=source.iid)
    assert after["error"] is None
    _run("const packet = " + json.dumps([before, after], ensure_ascii=True) + r""";
state = packet[0]; stageDuelState(packet[1]); check(); drain(); check();
assert.deepEqual(state, packet[1]);
""")


def test_departure_animation_keeps_measured_source_position_after_zone_removal():
    _run(r"""
const old = card(1), next = card(1, 'base');
state = dto(player('P1', [old]));
app.querySelector = selector => {
  if (selector === '[data-board-card-anchor="P1:card:1"]') {
    return {getBoundingClientRect: () => ({left: 400, top: 150, width: 100, height: 140})};
  }
  if (selector === '.board-animation-layer.live') {
    return {getBoundingClientRect: () => ({left: 100, top: 50, width: 1000, height: 500})};
  }
  return null;
};
stageDuelState(dto(player('P1', [], [next]), [move(old, 'hand', 'base')]));
assert.equal(state.players.human.hand.length, 0);
assert.equal(activeAnimationSourceAnchor.cssX, '35%');
assert.equal(activeAnimationSourceAnchor.cssY, '34%');
app.querySelector = () => null; // The next DOM render has removed the card.
const html = renderBoardAnchoredZoneMove(activeAnimationEvent);
assert.ok(html.includes('--from-x:35%; --from-y:34%;'));
drain(); assert.equal(activeAnimationSourceAnchor, null);
""")


def test_duplicate_replay_card_raises_an_error_with_instance_and_destination():
    _run(r"""
state = dto(player('P1', [card(1)]));
assert.throws(() => addVisualCardToArea(state.players.human, 'base', card(1, 'base')),
  /duplicated card 1 entering P1:base/);
assert.equal(state.players.human.base.length, 0);
""")


def test_real_full_hand_mulligan_response_keeps_every_render_within_capacity():
    from zz.web.session import GameSession

    session = GameSession(seed=712, mode="god")
    owner = session.engine.state.players[0]
    session.engine.draw(owner, 10 - len(owner.hand), record_event=False)
    before = session.state_dto()
    selected = [card.iid for card in owner.hand[:2]]
    after = session.choose(session.prompt["id"], "redraw_selected", {"selectedCardIids": selected})
    assert after["error"] is None
    _run("const packet = " + json.dumps([before, after], ensure_ascii=True) + r""";
state = packet[0]; stageDuelState(packet[1]); check(); drain(); check();
assert.equal(state.players.human.handCount, 10);
assert.deepEqual(state.players.human.hand, packet[1].players.human.hand);
assert.equal(state.players.human.deckCount, packet[1].players.human.deckCount);
""")


@pytest.mark.parametrize("acting_player", ["player_1", "player_2"])
@pytest.mark.parametrize("redraw_count", [1, 3, 6])
def test_online_opponent_mulligan_settles_anonymous_cards_and_unblocks_prompt(acting_player, redraw_count):
    from zz.multiplayer.actions import CHOOSE_PROMPT_OPTION, SubmittedAction
    from zz.multiplayer.match import AuthoritativeMatch, InitialMatchSpec

    match = AuthoritativeMatch(InitialMatchSpec.standard(match_id="anonymous-mulligan", seed=714))
    viewer = "player_2" if acting_player == "player_1" else "player_1"
    before = match.get_view_for(viewer)
    owner_view = match.get_view_for(acting_player)
    selected = [card["iid"] for card in owner_view["players"]["human"]["hand"][:redraw_count]]
    result = match.submit_action(SubmittedAction(
        match_id=match.match_id,
        player_id=acting_player,
        client_action_id="opponent-redraw",
        expected_revision=match.revision,
        action={
            "kind": CHOOSE_PROMPT_OPTION,
            "promptId": owner_view["prompt"]["id"],
            "optionId": "redraw_selected",
            "payload": {"selectedCardIids": selected},
        },
    ))
    assert result.accepted, result.rejection
    after = match.get_view_for(viewer)
    assert any(event["type"] == "draw" for event in after["animationEvents"])
    _run("const packet = " + json.dumps([before, after], ensure_ascii=True) + r""";
state = packet[0];
stageDuelState(packet[1]);
assert.equal(activePrompt(), null, 'prompt must wait for redraw animation');
while (activeAnimationEvent?.type !== 'draw') tick();
const returned = packet[1].animationEvents.filter(event => event.type === 'zone_move' && event.toArea === 'deck').length;
assert.equal(state.players.opponent.deckCount,
  packet[0].players.opponent.deckCount + returned - activeAnimationEvent.count,
  'anonymous returned cards must reach the deck before redraw');
drain(); check();
assert.equal(activeAnimationEvent, null);
assert.equal(pendingVisualState, null);
assert.equal(stagedDuelStateQueue.length, 0);
assert.deepEqual(state, packet[1], 'latest online revision must become visible');
assert.equal(activePrompt().id, packet[1].prompt.id, 'own mulligan must become actionable');
for (const snapshot of snapshots) {
  for (const hidden of snapshot.players.opponent.hand) {
    assert.equal(hidden.faceDown, true);
    assert.equal(hidden.iid, undefined);
    assert.equal(hidden.cardId, undefined);
  }
}
""")


def test_anonymous_opponent_hand_departure_uses_event_side_and_public_identity():
    _run(r"""
const hidden = () => ({faceDown: true, area: 'hand', ownerSide: 'P2'});
state = dto(player('P1', [card(1)]), [], null, player('P2', [hidden(), hidden()]));
const publicCard = card(20, 'field', 'P2');
const next = dto(player('P1', [card(1)]), [], null, player('P2', [hidden()], [], [publicCard]));
next.animationEvents = [move(publicCard, 'hand', 'field', 'P2')];
stageDuelState(next); check();
assert.equal(state.players.opponent.handCount, 1, 'public play must remove one anonymous source');
assert.equal(state.players.human.handCount, 1, 'other player must not lose a card');
assert.equal(state.players.opponent.field.length, 0, 'public destination waits for landing');
drain(); check();
assert.deepEqual(state, next);
""")


@pytest.mark.parametrize("area", ["hand", "deck"])
def test_face_up_visual_card_without_identity_is_rejected(area):
    _run("const destination = " + json.dumps(area) + r""";
state = dto(player('P1'));
const original = structuredClone(state.players.human);
assert.throws(() => addVisualCardToArea(state.players.human, destination, {area: destination, ownerSide: 'P1'}),
  /missing card identity/);
assert.deepEqual(state.players.human, original, 'invalid card must not change zone counts');
""")


def test_real_full_base_force_search_replacement_response_keeps_every_render_within_capacity():
    from zz.cards import CARD_REGISTRY
    from zz.enums import AreaType, CardType
    from zz.forces import F_OUROBOROS
    from zz.model import Card, CardInstance, ForceInstance
    from zz.web.session import GameSession

    session = GameSession(seed=713, mode="god")
    owner = session.engine.state.players[0]
    token = Card(id="mana_token", name_jp="無色マナ", name_en="Mana", type=CardType.MANA_TOKEN)
    owner.base = [CardInstance(card=token, owner=owner,
                               iid=session.engine.state.allocate_iid(), area=AreaType.BASE) for _ in range(10)]
    chosen = CardInstance(card=CARD_REGISTRY["white_00_01_02_00"], owner=owner,
                          iid=session.engine.state.allocate_iid(), area=AreaType.DECK)
    owner.deck = [chosen]
    force = ForceInstance(force=F_OUROBOROS, owner=owner, life=F_OUROBOROS.initial_life)
    owner.forces = [force]
    session._clear_prompt()
    session.engine.handle_force_destroy_base_search(force)
    assert session._drain_or_prompt_force_base_choices()
    before = session.state_dto()
    choose_card = session.choose(session.prompt["id"], session.prompt["options"][0]["id"])
    victim = next(option for option in session.prompt["options"] if option.get("cardIid") == owner.base[2].iid)
    replace = session.choose(session.prompt["id"], victim["id"])
    assert replace["error"] is None
    _run("const packet = " + json.dumps([before, choose_card, replace], ensure_ascii=True) + r""";
state = packet[0]; stageDuelState(packet[1]); check(); drain(); check();
stageDuelState(packet[2]); check(); drain(); check();
assert.equal(state.players.human.baseSummary.total, 10);
assert.deepEqual(state.players.human.base, packet[2].players.human.base);
assert.equal(state.players.human.deckCount, packet[2].players.human.deckCount);
""")


def test_base_core_destroy_removes_from_base_and_renders_core_shatter():
    _run(_source("renderCoreShatterMarkup") + "\n" + _source("renderBoardAnchoredDestroy") + r"""
const core = {...card(42, 'base'), cardId: 'colorless_00_00_04_03', manaColor: 'COLORLESS'};
const hououga = {...card(10, 'field'), cardId: 'green_10_01_EX03_00', manaColor: 'GREEN', rested: true};
const destroyEvent = {
  type: 'destroy',
  side: 'P1',
  fromArea: 'base',
  cause: 'effect',
  card: core,
  sourceCard: hououga,
};
state = dto(player('P1', [], [core], [hououga]));
const next = dto(player('P1', [], [], [{...hououga, rested: false}], []), [destroyEvent]);
stageDuelState(next);
check();
assert.equal(activeAnimationEvent.type, 'destroy');
assert.equal(state.players.human.base.length, 0, 'Core leaves Base at destroy animation start');
assert.equal(state.players.human.field.length, 1, 'Field minions must remain untouched');
assert.equal(state.players.human.trash.length, 0, 'Destroyed Core must not enter Trash');
const shatterHtml = renderBoardAnchoredDestroy(activeAnimationEvent);
assert.match(shatterHtml, /class="board-destroy [^"]*core-shatter/);
assert.match(shatterHtml, /core-shatter-ring/);
assert.match(shatterHtml, /core-shatter-cracks/);
assert.equal((shatterHtml.match(/class="core-shard core-shard-/g) || []).length, 6);
const replacementHtml = renderBoardAnchoredDestroy({...destroyEvent, cause: 'replacement'});
assert.match(replacementHtml, /fx-removal/);
assert.doesNotMatch(replacementHtml, /core-shatter/);
drain();
check();
assert.equal(state.players.human.base.length, 0);
assert.equal(state.players.human.trash.length, 0);
assert.equal(state.players.human.field[0].rested, false);
""")


def test_opponent_mappirat_revealed_deck_search_shows_face_and_keeps_hand_hidden():
    from zz.cards import CARD_REGISTRY
    from zz.enums import AreaType, Step
    from zz.model import CardInstance
    from zz.multiplayer.views import build_player_view, player_id_for_side
    from zz.web.session import GameSession

    session = GameSession(seed=101, mode="god")
    session._clear_prompt()
    engine = session.engine
    p1, p2 = engine.state.players
    engine.state.active_idx = 1
    engine.state.step = Step.MAIN
    p2.hand.clear()
    p2.field.clear()
    p2.base.clear()
    p2.deck.clear()
    rat = CardInstance(CARD_REGISTRY["colorless_01_02_02r_00"], p2, iid=engine.state.allocate_iid(), area=AreaType.HAND)
    mana = CardInstance(CARD_REGISTRY["yellow_00_01_00_00"], p2, iid=engine.state.allocate_iid(), area=AreaType.BASE)
    nymph_card = next(
        c for c in CARD_REGISTRY.values()
        if c.type.value == "b_minion" and c.dp == 0 and "ニンフ" in c.race_jp and c.printed_color.name != "COLORLESS"
    )
    nymph = CardInstance(nymph_card, p2, iid=engine.state.allocate_iid(), area=AreaType.DECK)
    p2.hand.append(rat)
    p2.base.append(mana)
    p2.deck.append(nymph)
    session._prompt_main_action()

    play_opt = next(o for o in session.prompt["options"] if o.get("kind") == "play_card" and o.get("iid") == rat.iid)
    session.choose(session.prompt["id"], play_opt["id"], {"paymentBaseIids": play_opt["paymentDefaultIids"]})
    p1_id = player_id_for_side("P1")
    before_p1 = build_player_view(session, player_id=p1_id, revision=1, state_hash="h1")

    pick_opt = next(o for o in session.prompt["options"] if o.get("cardIid") == nymph.iid)
    step2 = session.choose(session.prompt["id"], pick_opt["id"])
    assert any(r["reason"] == "deck_search" and r["card"]["cardId"] == nymph_card.id for r in step2["publicReveals"])
    search_moves = [
        ev for ev in step2["animationEvents"]
        if ev.get("type") == "zone_move" and ev.get("fromArea") == "deck" and ev.get("toArea") == "hand"
    ]
    assert len(search_moves) == 1 and search_moves[0].get("revealed") is True
    assert search_moves[0]["card"]["cardId"] == nymph_card.id

    after_p1 = build_player_view(
        session,
        player_id=p1_id,
        revision=2,
        state_hash="h2",
        animation_events=step2["animationEvents"],
        public_reveals=step2["publicReveals"],
    )
    assert any(r["card"]["cardId"] == nymph_card.id for r in after_p1["publicReveals"])
    p1_search_move = next(
        ev for ev in after_p1["animationEvents"]
        if ev.get("type") == "zone_move" and ev.get("fromArea") == "deck" and ev.get("toArea") == "hand"
    )
    assert p1_search_move["revealed"] is True
    assert p1_search_move["card"]["cardId"] == nymph_card.id
    assert p1_search_move["card"].get("faceDown") is not True
    assert all(c.get("faceDown") is True and "cardId" not in c for c in after_p1["players"]["opponent"]["hand"])

    _run("const packet = " + json.dumps([before_p1, after_p1], ensure_ascii=True) + r""";
state = packet[0];
stageDuelState(packet[1]);
assert.equal(activeAnimationEvent.type, 'zone_move');
assert.equal(activeAnimationEvent.revealed, true);
assert.equal(animationEventDuration(activeAnimationEvent), 1180);
const html = renderBoardAnchoredZoneMove(activeAnimationEvent);
assert.match(html, /class="board-zone-move [^"]*search-to-hand/);
assert.match(html, /board-search-reveal-aura/);
assert.match(html, /board-search-reveal-badge/);
drain();
check();
assert.equal(state.players.opponent.hand.length, 1);
assert.equal(state.players.opponent.hand[0].faceDown, true);
assert.equal(state.players.opponent.hand[0].cardId, undefined);
""")


def test_damage_clears_pending_attack_and_updates_life_immediately_before_later_events():
    _run(r"""
const attacker = card(5, 'field', 'P2');
const drawn = card(9, 'hand', 'P1');
const initialHuman = player('P1');
initialHuman.life = 10;
const initialOpponent = player('P2', [], [], [attacker]);
state = {
  ...dto(initialHuman, [], null, initialOpponent),
  pendingAttack: {type: 'attack', side: 'P2', attackerIid: 5, targetKind: 'player', targetSide: 'P1'},
};
const afterHuman = player('P1', [drawn]);
afterHuman.life = 8;
const next = {
  ...dto(afterHuman, [
    {type: 'damage', side: 'P1', targetKind: 'player', amount: 2},
    draw([drawn]),
  ], null, initialOpponent),
  pendingAttack: null,
};
stageDuelState(next);
assert.equal(activeAnimationEvent.type, 'damage');
assert.equal(state.pendingAttack, null, 'resolved attack line clears when damage hits');
assert.equal(state.players.human.life, 10, 'pre-damage life holds while damage impact plays');
tick();
assert.equal(activeAnimationEvent.type, 'draw');
assert.equal(state.players.human.life, 8, 'life updates immediately when damage finishes');
assert.equal(state.pendingAttack, null);
drain();
check();
assert.equal(state.players.human.life, 8);
assert.equal(state.pendingAttack, null);
""")


def test_destroy_without_an_explicit_area_defaults_to_field_and_preserves_base():
    _run(r"""
const base = card(8, "base");
const victim = card(10, "field");
const event = {type:"destroy", side:"P1", cause:"battle", card:victim};
state = dto(player("P1", [], [base], [victim]));
stageDuelState(dto(player("P1", [], [base], [], [card(10, "trash")]), [event]));
check();
assert.equal(activeAnimationEvent.type, "destroy");
assert.deepEqual(state.players.human.base.map(c=>c.iid), [8]);
assert.equal(state.players.human.field.length, 0);
drain();
assert.deepEqual(state.players.human.trash.map(c=>c.iid), [10]);
""")
