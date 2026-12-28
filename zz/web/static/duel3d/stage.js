// Live duel presentation. The existing animation queue is the only clock for play.
(function (root) {
  "use strict";

  function gesture(event) {
    if (!event?.side) return null;
    if (event.type === "attack") return "Attack";
    if (event.type === "damage" && event.amount > 0 &&
        ["player", "force"].includes(event.targetKind)) return "Hit";
    if (event.type === "zone_move" && event.fromArea === "hand" &&
        ["field", "base", "resolving"].includes(event.toArea)) return "Play";
    return null;
  }

  function thinkingSide(state, prompt, advice, answer) {
    if (state.gameOver) return null;
    if (advice) return prompt?.playerSide || state.players.human.side;
    if (prompt && answer && answer.promptId === prompt.id) return null;
    if (prompt?.playerSide) return prompt.playerSide;
    // A block choice belongs to the defender, even when playerSide is omitted.
    if (prompt?.kind === "blocker") {
      return state.pendingAttack?.targetSide ||
        [state.players.human, state.players.opponent].find(p => p.side !== state.activeSide)?.side;
    }
    return state.activeSide;
  }

  // Damage DTOs may have no attacker. Only reuse a matching public intent
  // that was consumed on this very step. A block always cancels that intent.
  function resolvedStrike(pending, event, next, log) {
    if (!pending || next || event?.type !== "damage" || !(event.amount > 0)) return null;
    if (pending.targetSide !== event.side || pending.targetKind !== event.targetKind) return null;
    if (event.targetKind === "force" && pending.targetForceId !== event.forceId) return null;
    // When the session gives us a battle log, verify that the last declaration
    // was explicitly unblocked. A triggered spell can also produce damage.
    if (log?.length) {
      const attack=log.findLast(row=>row.type==="attack_target");
      const block=log.findLast(row=>row.type==="block");
      if (!attack || attack.attacker?.iid!==pending.attackerIid || block?.blocked!==false ||
          block.eventIndex<=attack.eventIndex) return null;
    }
    return pending;
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { gesture, thinkingSide, resolvedStrike };
    return;
  }

  const system = matchMedia("(prefers-reduced-motion: reduce)");
  let screen = null;
  function reset() {
    if (screen) {
      endEvent();
      screen.impact?.dispose();
      for (const slot of screen.slots) slot.actor?.dispose();
      screen = null;
    }
    document.body.classList.remove("zz-live");
  }

  function attach(board) {
    const slots = ["top", "bottom"].map((place, i) => ({
      place, fallback: i ? "Dete000" : "Wrec000", actor:null, request:0,
    }));
    const current = { board, slots, last: null, reduced: false };
    import("./impact.js").then(({createArena}) => {
      if (screen === current) current.impact = createArena(board);
    }).catch(error => console.warn("[Duel] Standard card motion", error));
    return current;
  }

  function dress(slot, target) {
    const id=target?.dataset.pilotModel ?? slot.fallback;
    if(slot.model===id)return;
    const owner=screen, request=++slot.request;
    slot.model=id;
    slot.actor?.dispose();
    slot.actor=null;
    if(!id)return;
    const frame=root.ZZWardrobe?.measure(id);
    // Panel data can only select installed models, never an arbitrary URL.
    if(!frame && id!==slot.fallback)return;
    import("./actors.js").then(async ({createPilot})=>{
      if(screen!==owner || request!==slot.request)return;
      const actor=await createPilot(id,{friendly:slot.place==="bottom",frame});
      if(screen!==owner || request!==slot.request)return actor.dispose();
      slot.actor=actor;
      updateActor(slot);
    }).catch(error=>console.warn("[Duel] Using portrait for "+id,error));
  }

  function updateActor(slot) {
    if (!slot.host || !slot.actor) return;
    slot.actor.bind(slot.host);
    slot.actor.update(slot.action, slot.thinking, screen.reduced, slot.trigger, slot.waitUntil);
  }

  // Keep sound preloading in the game. Offset the existing samples by their
  // measured attack times so the transient, contact and recoil coincide.
  function timeSound(event, play) {
    if (!screen?.impact || screen.reduced || document.hidden) return false;
    if (!["damage", "block", "zone_move"].includes(event.type)) return false;
    const owner = screen;
    const sound = { event, play, timer: 0 };
    owner.sound = sound;
    // Queue setup and rendering occur in the same task. If the presenter
    // declines, keep the original timing even if the board was never drawn.
    queueMicrotask(() => {
      if (screen !== owner || owner.sound !== sound || sound.timer) return;
      owner.sound = null;
      play();
    });
    return true;
  }

  function endEvent() {
    if (!screen) return;
    if (screen.sound?.timer) {
      clearTimeout(screen.sound.timer);
      screen.sound = null;
    }
    screen.impact?.clear();
  }

  function present(event, source, target, layer, started, duration) {
    if (!screen?.impact || screen.reduced || !layer) return false;
    try {
      const caster = screen.slots.find(slot => slot.trigger === event && slot.action === "Play");
      const beat = screen.impact.begin({event, source, target, layer, started, duration,
        strike:screen.strike, grip:caster?.actor?.grip});
      if (!beat) return false;
      const sound = screen.sound;
      if (sound?.event === event) {
        const lead = event.type === "zone_move" ? (event.toArea === "base" ? 90 : 550) : 32;
        sound.timer = setTimeout(() => {
          if (screen?.sound !== sound) return;
          screen.sound = null;
          sound.play();
        }, Math.max(0, started + beat.contact - lead - performance.now()));
      }
      return true;
    } catch (error) {
      console.warn("[Duel] Using standard flight", error);
      screen.impact.clear();
      return false;
    }
  }

  function sync(app, live, event, thinking, reduced, pending, log) {
    const board = live && app.querySelector(".duel-board");
    if (board !== screen?.board) reset();
    if (!board) return;
    document.body.classList.add("zz-live");
    if (!screen) screen = attach(board);
    screen.setting = reduced;
    screen.reduced = reduced || system.matches;
    if (screen.reduced) endEvent();
    if (screen.last !== event) {
      screen.strike = resolvedStrike(screen.pending, event, pending, log);
      screen.waitUntil = screen.strike && screen.impact ? performance.now() + screen.impact.hitTime : 0;
    }
    screen.pending = event?.type === "block" ? null : pending;
    const action = gesture(event);
    for (const slot of screen.slots) {
      const panel = board.querySelector(".cockpit." + slot.place);
      if (!panel) continue;
      const target = panel.querySelector("[data-player-side]");
      dress(slot,target);
      const side = target?.dataset.playerSide;
      slot.host = target?.querySelector(".pilot-codeman-stage") || target;
      slot.thinking = !!side && side === thinking;
      slot.action = action && side === event.side ? action : null;
      slot.trigger = slot.action ? event : null;
      panel.toggleAttribute("data-priority", slot.thinking);
      slot.waitUntil = slot.action === "Hit" ? screen.waitUntil : 0;
      updateActor(slot);
    }
    screen.last = event;
  }

  system.addEventListener("change", () => {
    if (!screen) return;
    screen.reduced = screen.setting || system.matches;
    if (screen.reduced) endEvent();
    screen.slots.forEach(updateActor);
  });
  root.ZZStage = { sync, reset, thinkingSide, present, endEvent, timeSound };
})(globalThis);
