// Cyber Hack: phone client for the second game mode.
//
// Loaded after game.js and uses its helpers ($, el, show, socket, state,
// TOKEN, toast, banner, buildPuzzle, audio...). game.js calls renderCyber()
// whenever the room is in a Cyber Hack phase ("hacking" or "results").
//
// Like Hot Potato, the phone is dumb: the server owns the money, the puzzles
// and the answers. We only send "cy_answer" and "cy_hack".

"use strict";

// ---------------------------------------------------------------------------
// Sounds (Web Audio, no files): key clicks, beeps, alarm, background pulse
// ---------------------------------------------------------------------------
function beep(freq, length, type = "square", volume = 0.08, when = 0) {
  if (!audio) return;
  const t = audio.currentTime + when;
  const osc = audio.createOscillator();
  const gain = audio.createGain();
  osc.type = type;
  osc.frequency.value = freq;
  gain.gain.setValueAtTime(volume, t);
  gain.gain.exponentialRampToValueAtTime(0.001, t + length);
  osc.connect(gain).connect(audio.destination);
  osc.start(t);
  osc.stop(t + length + 0.02);
}

const cySound = {
  key: () => beep(1800 + Math.random() * 600, 0.025, "square", 0.04),        // typing click
  gain: () => { beep(880, 0.06); beep(1320, 0.08, "square", 0.08, 0.07); },  // money in
  steal: () => [660, 880, 1100, 1320].forEach((f, i) => beep(f, 0.07, "square", 0.08, i * 0.06)),
  lose: () => [700, 520, 380].forEach((f, i) => beep(f, 0.12, "sawtooth", 0.1, i * 0.1)),
  alarm: () => { for (let i = 0; i < 6; i++) beep(i % 2 ? 620 : 900, 0.14, "sawtooth", 0.12, i * 0.15); },
  wrong: () => beep(140, 0.35, "sawtooth", 0.2),
  pulse: (final) => beep(final ? 110 : 82, 0.09, "triangle", 0.12),           // background beat
};

// Typing clicks on every tap inside the cyber screen.
document.addEventListener("pointerdown", () => {
  if (document.body.classList.contains("cyber")) cySound.key();
});

// Background beat: once a second, twice a second in the final minute.
let cyPulseTimer = null;
function cyPulseLoop() {
  clearTimeout(cyPulseTimer);
  const c = state && state.cyber;
  if (!c || c.over || state.phase !== "hacking") { cyPulseTimer = null; return; }
  cySound.pulse(c.final_minute);
  cyPulseTimer = setTimeout(cyPulseLoop, c.final_minute ? 500 : 1000);
}

// ---------------------------------------------------------------------------
// Timer: the server sends ms_left with every state; we count down locally.
// ---------------------------------------------------------------------------
let cyEndsAt = 0;          // performance.now() when the game ends
let cyTimerInterval = null;

function cyDrawTimer() {
  const left = Math.max(0, cyEndsAt - performance.now());
  const total = Math.ceil(left / 1000);
  const text = `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
  const t = $("cy-timer");
  if (t.textContent !== text) t.textContent = text;
}

// ---------------------------------------------------------------------------
// Money animations
// ---------------------------------------------------------------------------
function cyFloat(text, lose) {
  const f = el("div", "float" + (lose ? " lose" : ""), text);
  $("cy-floats").append(f);
  setTimeout(() => f.remove(), 1300);
}

// ---------------------------------------------------------------------------
// Events from the server
// ---------------------------------------------------------------------------
socket.on("cy_gain", (d) => {
  cySound.gain();
  cyFloat(`+$${d.amount}`, false);
});

let cyWhyTimer = null;
socket.on("cy_wrong", (d) => {
  cySound.wrong();
  if (navigator.vibrate) navigator.vibrate(150);
  // ALARM flash over the card, then the one-line "why" so you learn the trick.
  show($("cy-alarm"), true);
  setTimeout(() => show($("cy-alarm"), false), 700);
  const why = $("cy-why");
  why.textContent = "> " + d.why;
  show(why, true);
  clearTimeout(cyWhyTimer);
  cyWhyTimer = setTimeout(() => show(why, false), 4500);
});

socket.on("cy_unlocked", () => {
  cySound.steal();
  banner("🔓 PLAYER HACKING UNLOCKED", null, 2500);
  if (navigator.vibrate) navigator.vibrate([60, 40, 60]);
});

socket.on("cy_intrusion", (d) => {
  cySound.alarm();
  banner(`⚠️ INTRUSION DETECTED from ${d.name}`, null, 2500);
  if (navigator.vibrate) navigator.vibrate([300, 100, 300, 100, 300]);
});

socket.on("cy_final_minute", () => {
  banner("⏰ FINAL MINUTE: steals x2", null, 2500);
  cySound.alarm();
});

socket.on("cy_hack_result", (d) => {
  const iAmAttacker = d.attacker === TOKEN;
  let icon, text, bad;
  if (d.result === "stolen") {
    if (iAmAttacker) {
      icon = "💸";
      text = `You stole $${d.amount} from ${d.target_name}!` +
             (d.doubled ? " (x2)" : "") + (d.bounty ? ` +$50 BOUNTY` : "");
      cyFloat(`+$${d.amount + (d.bounty ? 50 : 0)}`, false);
      cySound.steal();
    } else {
      icon = "🏴‍☠️";
      text = `${d.attacker_name} stole $${d.amount} from you!`;
      cyFloat(`-$${d.amount}`, true);
      cySound.lose();
      bad = true;
    }
  } else if (iAmAttacker) {
    icon = "🚨";
    text = `TRACED by ${d.target_name}! You lost $${d.amount}`;
    if (d.amount) cyFloat(`-$${d.amount}`, true);
    cySound.lose();
    bad = true;
  } else {
    icon = "🛡️";
    text = `Hack blocked! ${d.attacker_name} got TRACED` + (d.amount ? ` (+$${d.amount})` : "");
    if (d.amount) cyFloat(`+$${d.amount}`, false);
    cySound.steal();
  }
  $("cy-result-icon").textContent = icon;
  $("cy-result-text").textContent = text;
  $("cy-result").classList.toggle("bad", !!bad);
  flashOverlay("cy-result", 2200);
});

socket.on("cy_game_over", () => {
  show($("cy-picker"), false);
  cySound.alarm();
});

// ---------------------------------------------------------------------------
// Target picker
// ---------------------------------------------------------------------------
$("cy-hack-btn").onclick = () => {
  drawTargetPicker();
  show($("cy-picker"), true);
};
$("cy-picker-close").onclick = () => show($("cy-picker"), false);

// Every other player, with the reason they can't be hacked right now (if any).
function drawTargetPicker() {
  const c = state.cyber;
  const box = $("cy-targets");
  box.replaceChildren();
  for (const p of c.players) {
    if (p.token === TOKEN) continue;
    let why = "";
    if (!p.unlocked) why = "🔒 locked";
    else if (p.busy) why = "busy";
    else if (c.me.cooldown.includes(p.token)) why = "cooldown";
    else if (p.money < 1) why = "$0";
    const b = el("button");
    b.append(el("span", null, p.name + (p.bounty ? " 💰" : "")));
    b.append(el("small", null, why || `$${p.money}`));
    b.disabled = !!why;
    b.onclick = () => {
      show($("cy-picker"), false);
      socket.emit("cy_hack", { target: p.token });
    };
    box.append(b);
  }
}

// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------
let cyShownSig = null;
let cyAwardsShownFor = null;
let cyAwardTimers = [];

// Called by game.js when we leave the cyber screen.
window.cyberReset = function () {
  clearInterval(cyTimerInterval);
  cyTimerInterval = null;
  clearTimeout(cyPulseTimer);
  cyPulseTimer = null;
  cyShownSig = null;
  cyAwardsShownFor = null;
  document.body.classList.remove("intrusion", "final-minute");
  show($("cy-picker"), false);
};

window.renderCyber = function () {
  const c = state.cyber;
  if (!c) return;

  // timer
  cyEndsAt = performance.now() + c.ms_left;
  if (!cyTimerInterval) cyTimerInterval = setInterval(cyDrawTimer, 250);
  cyDrawTimer();
  $("cy-timer").classList.toggle("final", c.final_minute && !c.over);
  show($("cy-final"), c.final_minute && !c.over);
  document.body.classList.toggle("final-minute", c.final_minute && !c.over);
  if (state.phase === "hacking" && !cyPulseTimer) cyPulseLoop();

  const over = state.phase === "results";
  show($("cy-play"), !over);
  show($("cy-results"), over);
  if (over) {
    document.body.classList.remove("intrusion");
    return renderCyberResults();
  }
  cyAwardsShownFor = null;

  const me = c.me;
  document.body.classList.toggle("intrusion", !!(me.hack && me.hack.role === "target"));

  // scoreboard: richest first
  const list = $("cy-players");
  list.replaceChildren();
  for (const p of c.players) {
    const li = el("li", (p.token === TOKEN ? "me " : "") + (p.unlocked ? "" : "locked"));
    li.append(el("span", null, p.unlocked ? "🔓" : "🔒"));
    const name = el("span", "name" + (p.connected ? "" : " offline"), p.name + (p.token === TOKEN ? " (you)" : ""));
    li.append(name);
    if (p.bounty) li.append(el("span", "tag-bounty", "💰 BOUNTY"));
    if (p.under_attack) li.append(el("span", "tag-attack", "⚠️ UNDER ATTACK"));
    li.append(el("span", "cash", `$${p.money}`));
    list.append(li);
  }

  $("cy-money").textContent = `$${me.money}`;

  // status line + the hack race
  const status = $("cy-status");
  const race = $("cy-race");
  status.className = "cy-status";
  if (me.hack) {
    const h = me.hack;
    if (h.role === "attacker") {
      status.textContent = `💻 HACKING ${playerName(h.target)}: solve ${c.attack_needed} before their firewall holds`;
      status.classList.add("attack");
    } else {
      status.textContent = `⚠️ INTRUSION DETECTED from ${playerName(h.attacker)}: solve ${c.defend_needed} to block!`;
      status.classList.add("defend");
    }
    $("cy-bar-attack").style.width = `${(100 * h.attack_progress) / c.attack_needed}%`;
    $("cy-bar-defend").style.width = `${(100 * h.defend_progress) / c.defend_needed}%`;
    $("cy-n-attack").textContent = `${h.attack_progress}/${c.attack_needed}`;
    $("cy-n-defend").textContent = `${h.defend_progress}/${c.defend_needed}`;
    show(race, true);
  } else {
    const streak = me.streak > 0 ? ` · streak ${me.streak}` : "";
    status.textContent = me.unlocked
      ? `🏦 BANK${streak}`
      : `🏦 BANK${streak} · 🔒 unlock hacking at $${c.unlock_at} (earned $${me.earned})`;
    show(race, false);
  }

  // puzzle (redraw only when it actually changed)
  const card = $("cy-card");
  if (me.puzzle) {
    const sig = me.puzzle.id;
    if (sig !== cyShownSig) {
      cyShownSig = sig;
      $("cy-instruction").textContent = me.puzzle.instruction;
      buildPuzzle(me.puzzle, $("cy-display"), $("cy-options"), false, (choice) => {
        socket.emit("cy_answer", { puzzle_id: me.puzzle.id, choice });
      });
    }
    card.style.opacity = "1";
  } else {
    // locked out after a wrong answer: keep the old puzzle greyed out
    card.style.opacity = "0.35";
    $("cy-options").querySelectorAll("button").forEach((b) => (b.disabled = true));
    cyShownSig = null;
  }

  // Hack button
  const btn = $("cy-hack-btn");
  show(btn, me.unlocked);
  btn.disabled = !!me.hack || me.traced;
  btn.textContent = me.traced ? "🚨 TRACED: lie low…" : me.hack ? "💻 Hack in progress" : "💻 Hack a player";
  if ((me.hack || me.traced) && !$("cy-picker").classList.contains("hidden")) show($("cy-picker"), false);
  if (!$("cy-picker").classList.contains("hidden")) drawTargetPicker();

  // ticker feed
  const feed = $("cy-feed");
  feed.replaceChildren(...c.feed.map((line) => el("div", null, "> " + line)));
};

function renderCyberResults() {
  const c = state.cyber;
  const res = c.results;
  if (!res) return;
  const isHost = state.host === TOKEN;
  renderModePicker($("cy-modes"));
  $("cy-again-btn").textContent = `Play again: ${MODE_INFO[state.mode].icon} ${MODE_INFO[state.mode].name}`;

  const key = state.code + ":" + res.ranking.map((r) => r.token + r.money).join();
  if (cyAwardsShownFor === key) return;
  cyAwardsShownFor = key;

  const ranking = $("cy-ranking");
  ranking.replaceChildren();
  for (const r of res.ranking) {
    const li = el("li", null, r.name + (r.token === TOKEN ? " (you)" : ""));
    li.append(el("span", null, `$${r.money}`));
    ranking.append(li);
  }

  // award cards one after another, then Play Again + mode picker
  const box = $("cy-awards");
  box.replaceChildren();
  cyAwardTimers.forEach(clearTimeout);
  cyAwardTimers = [];
  show($("cy-again-btn"), false);
  show($("cy-modes"), false);
  show($("cy-over-wait"), false);
  res.awards.forEach((a, i) => {
    cyAwardTimers.push(setTimeout(() => {
      const card = el("div", "award");
      card.append(el("div", "award-icon", a.icon));
      const text = el("div");
      text.append(el("div", "award-title", a.title));
      text.append(el("div", "award-who", a.winners.join(", ")));
      text.append(el("div", "award-detail", a.detail));
      card.append(text);
      box.append(card);
      cySound.gain();
    }, 800 + i * 1500));
  });
  cyAwardTimers.push(setTimeout(() => {
    show($("cy-again-btn"), isHost);
    show($("cy-modes"), isHost);
    show($("cy-over-wait"), !isHost);
  }, 800 + res.awards.length * 1500));
}

$("cy-again-btn").onclick = () => socket.emit("play_again");
$("cy-leave-btn").onclick = () => leave();
