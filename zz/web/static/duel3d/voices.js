// Local voice playback only. No game actions or rendering wait on the audio.
(function (root) {
  "use strict";
  const idleMs = 20000, storageKey = "zz.duel.voiceVolume";

  function pilotKey(pilot) {
    return pilot?.model === "Wrec100" ? "Wrec100" : pilot?.id;
  }

  function reaction(event, localSide, logEvents) {
    if (!event) return null;
    if (event.type === "game_result" && localSide && event.winnerSide) {
      return [localSide, event.winnerSide === localSide ? "win" : "lose"];
    }
    // Manual colorless placement advances directly to Main without a zone move.
    if (event.type === "phase" && event.phase === "main") {
      const action = logEvents?.findLast(row => row?.type === "action" && row.actorSide === event.side);
      if (action?.actionKind === "place_colorless_mana") return [event.side, "base"];
    }
    if (event.type === "attack") return [event.side, "attack"];
    if (event.type === "block") return [event.blocker?.ownerSide || event.targetSide, "guard"];
    if (event.type === "damage" && event.amount > 0) {
      if (event.targetKind === "player") return [event.side, "hit"];
      if (event.targetKind === "force") return [event.side, "force"];
    }
    if (event.type === "zone_move" && !event.card?.faceDown) {
      if (event.fromArea === "hand") {
        if (event.toArea === "field") return [event.side, "play"];
        if (event.toArea === "resolving" && event.cause === "cast_start") return [event.side, "magic"];
        if (event.toArea === "base" && event.card?.type === "b_minion") return [event.side, "base"];
      }
      if (event.fromArea === "removed" && event.toArea === "base" && event.card?.type === "mana_token") {
        return [event.side, "base"];
      }
    }
    return null;
  }

  function suggestion(prompt, advice, cardType) {
    if (!prompt || !advice?.available || advice.promptId !== prompt.id ||
        (advice.playerSide && advice.playerSide !== prompt.playerSide)) return null;
    const option = prompt.options?.find(o => o.id === advice.optionId);
    if (!option) return null;
    if (prompt.kind === "attack_target") {
      if (option.kind === "force") return "suggestForce";
      if (option.kind === "player") return "suggestLife";
      if (option.kind === "minion") return "suggestAttack";
    }
    switch (option.kind) {
      case "attack": return "suggestAttack";
      case "move_card": return option.direction === "field_to_base" ? "suggestReturnBase" : "advice";
      case "place_colorless_mana":
      case "force_base_choice":
      case "play_to_base": return "suggestBase";
      case "blocker": return "suggestBlock";
      case "end_turn": return "suggestEnd";
      case "flash_pass": return "suggestPass";
      case "play_card": {
        const type = cardType?.(option.iid ?? option.cardIid);
        if (type === "magic") return "suggestMagic";
        if (type === "f_minion") return "suggestSummon";
      }
    }
    return "advice";
  }

  function create(bank, env = root) {
    const bags = new Map(), lastClips = new Map();
    let playing = null, pending = null, timer = null, volume = 78;
    try {
      const saved = env.localStorage.getItem(storageKey);
      if (saved !== null && Number.isFinite(+saved)) volume = Math.max(0, Math.min(100, +saved));
    } catch (_) {} // Private browsing may deny storage.
    function choose(id, lines) {
      let bag = bags.get(lines);
      if (!bag) bags.set(lines, bag = { pool: [] });
      if (!bag.pool.length) {
        const pool = bag.pool = lines.slice();
        for (let i = pool.length - 1; i; i--) {
          const j = Math.floor(env.Math.random() * (i + 1));
          [pool[i], pool[j]] = [pool[j], pool[i]];
        }
      }
      const pool = bag.pool;
      if (pool.length > 1 && pool[pool.length - 1] === lastClips.get(id)) {
        [pool[0], pool[pool.length - 1]] = [pool[pool.length - 1], pool[0]];
      }
      const clip = pool.pop();
      lastClips.set(id, clip);
      return clip;
    }
    function silence() {
      const previous = playing;
      playing = null;
      previous?.audio.pause();
    }
    function speak(id, cue) {
      if (!volume || !id || !cue || env.document.hidden || !env.Audio) return;
      const group = bank[id];
      if (!group) return;
      const advice = cue === "advice" || cue.startsWith("suggest");
      const specific = group[cue] ||
        (cue === "suggestAttack" ? group.attack : cue === "suggestReturnBase" ? group.suggestBase : null);
      const lines = specific || (advice ? group.advice : cue === "force" ? group.hit : null);
      if (!lines?.length) return;
      if (playing && (cue === "think" || cue === "play" || (cue === "base" && playing.cue === "base"))) return;
      const clip = choose(id, lines);
      try {
        const audio = new env.Audio("/static/duel3d/voices/" + encodeURIComponent(clip) + ".mp3");
        silence();
        playing = {audio, cue, advice};
        const done = () => { if (playing?.audio === audio) playing = null; };
        audio.onended = audio.onerror = done;
        audio.volume = volume / 100;
        audio.play()?.catch(done);
      } catch (_) {
        playing = null;
      }
    }
    function arm() {
      env.clearTimeout(timer);
      timer = null;
      if (!pending || pending.busy || !volume || env.document.hidden) return;
      timer = env.setTimeout(() => {
        timer = null;
        if (pending && !pending.busy) speak(pending.id, "think");
      }, idleMs);
    }
    function input() {
      if (playing?.cue === "think") silence();
      if (pending) arm();
    }
    function waitForPlayer(key, id, busy = false) {
      if (!pending && !key) return;
      if (pending?.key === key && pending?.id === id) {
        if (pending.busy !== busy) {
          pending.busy = busy;
          arm();
        }
        return;
      }
      if (playing?.cue === "think" || playing?.advice) silence();
      pending = key && bank[id] ? {key, id, busy} : null;
      arm();
    }
    function reset() {
      pending = null;
      arm();
      silence();
    }
    function setVolume(value, persist = true) {
      if (!Number.isFinite(+value)) return;
      volume = Math.max(0, Math.min(100, Math.round(+value)));
      if (!volume) silence();
      if (playing) playing.audio.volume = volume / 100;
      if (persist) {
        try { env.localStorage.setItem(storageKey, String(volume)); } catch (_) {}
      }
      arm();
    }
    return {speak, waitForPlayer, input, reset, silence, setVolume, get volume() { return volume; }};
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = {create, reaction, suggestion, pilotKey, idleMs};
    return;
  }
  const voice = create(root.ZZVoiceBank || {});
  root.ZZVoice = Object.assign(voice, {reaction, suggestion, pilotKey});
  for (const type of ["pointerdown", "keydown", "wheel", "touchstart"]) {
    document.addEventListener(type, voice.input, {passive:true, capture:true});
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) voice.silence();
    else voice.input();
  });
  root.addEventListener("pagehide", voice.reset);
  root.addEventListener("storage", event => {
    if (event.key === storageKey && event.newValue !== null) voice.setVolume(event.newValue, false);
  });
})(globalThis);
