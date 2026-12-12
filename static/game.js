// Hot Potato: phone client.
//
// The phone is "dumb" on purpose: the server sends the full room state after
// every change and we just redraw. The phone never knows the puzzle answer or
// how long the fuse is. It only sends taps ("answer", "throw", ...).

"use strict";

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------
const $ = (id) => document.getElementById(id);

// Create an element safely (textContent, never innerHTML, so player names
// can't inject HTML).
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function show(node, visible) {
  node.classList.toggle("hidden", !visible);
}

let toastTimer = null;
function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  show(t, true);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => show(t, false), 2500);
}

// ---------------------------------------------------------------------------
// Identity: a random token in localStorage = your seat. Refresh = same seat.
// ---------------------------------------------------------------------------
function getToken() {
  let token = localStorage.getItem("hp_token");
  if (!token) {
    const bytes = new Uint8Array(16);
    crypto.getRandomValues(bytes);
    token = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
    localStorage.setItem("hp_token", token);
  }
  return token;
}
const TOKEN = getToken();

$("name").value = localStorage.getItem("hp_name") || "";

function savedName() {
  const name = $("name").value.trim();
  localStorage.setItem("hp_name", name);
  return name;
}

// ---------------------------------------------------------------------------
// Sound: everything is synthesized with the Web Audio API (no files).
// iOS only allows audio after a user tap, so we create/resume the
// AudioContext on the first touch.
// ---------------------------------------------------------------------------
let audio = null;

function unlockAudio() {
  try {
    if (!audio) audio = new (window.AudioContext || window.webkitAudioContext)();
    if (audio.state === "suspended") audio.resume();
    // Playing a silent blip inside the tap handler fully unlocks iOS.
    const src = audio.createBufferSource();
    src.buffer = audio.createBuffer(1, 1, 22050);
    src.connect(audio.destination);
    src.start(0);
  } catch (e) { /* no audio, no problem */ }
}
document.addEventListener("pointerdown", unlockAudio);
document.addEventListener("touchend", unlockAudio);

// A short "tock" for the bomb tick.
function playTick(high) {
  if (!audio) return;
  const t = audio.currentTime;
  const osc = audio.createOscillator();
  const gain = audio.createGain();
  osc.type = "square";
  osc.frequency.value = high ? 1200 : 800;
  gain.gain.setValueAtTime(0.12, t);
  gain.gain.exponentialRampToValueAtTime(0.001, t + 0.05);
  osc.connect(gain).connect(audio.destination);
  osc.start(t);
  osc.stop(t + 0.06);
}

// White noise buffer, reused by whoosh + explosion.
function noiseBuffer(seconds) {
  const buf = audio.createBuffer(1, audio.sampleRate * seconds, audio.sampleRate);
  const data = buf.getChannelData(0);
  for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1;
  return buf;
}

// Throw: noise through a band-pass filter that sweeps up = "whoosh".
function playWhoosh() {
  if (!audio) return;
  const t = audio.currentTime;
  const src = audio.createBufferSource();
  src.buffer = noiseBuffer(0.4);
  const filter = audio.createBiquadFilter();
  filter.type = "bandpass";
  filter.Q.value = 2;
  filter.frequency.setValueAtTime(300, t);
  filter.frequency.exponentialRampToValueAtTime(3000, t + 0.3);
  const gain = audio.createGain();
  gain.gain.setValueAtTime(0.001, t);
  gain.gain.exponentialRampToValueAtTime(0.6, t + 0.08);
  gain.gain.exponentialRampToValueAtTime(0.001, t + 0.38);
  src.connect(filter).connect(gain).connect(audio.destination);
  src.start(t);
}

// Explosion: low-passed noise that decays + a deep falling "thump".
function playExplosion() {
  if (!audio) return;
  const t = audio.currentTime;
  const src = audio.createBufferSource();
  src.buffer = noiseBuffer(1.6);
  const filter = audio.createBiquadFilter();
  filter.type = "lowpass";
  filter.frequency.setValueAtTime(2500, t);
  filter.frequency.exponentialRampToValueAtTime(120, t + 1.5);
  const gain = audio.createGain();
  gain.gain.setValueAtTime(1.0, t);
  gain.gain.exponentialRampToValueAtTime(0.001, t + 1.5);
  src.connect(filter).connect(gain).connect(audio.destination);
  src.start(t);

  const osc = audio.createOscillator();
  const g2 = audio.createGain();
  osc.frequency.setValueAtTime(120, t);
  osc.frequency.exponentialRampToValueAtTime(30, t + 0.8);
  g2.gain.setValueAtTime(0.9, t);
  g2.gain.exponentialRampToValueAtTime(0.001, t + 0.9);
  osc.connect(g2).connect(audio.destination);
  osc.start(t);
  osc.stop(t + 1);
}

// Short "wrong" buzz.
function playBuzz() {
  if (!audio) return;
  const t = audio.currentTime;
  const osc = audio.createOscillator();
  const gain = audio.createGain();
  osc.type = "sawtooth";
  osc.frequency.value = 110;
  gain.gain.setValueAtTime(0.25, t);
  gain.gain.exponentialRampToValueAtTime(0.001, t + 0.3);
  osc.connect(gain).connect(audio.destination);
  osc.start(t);
  osc.stop(t + 0.32);
}

// The tick loop runs while a round is being played. It speeds up after the
// server says "hurry" (we never know the exact time left).
let tickTimer = null;
let tickHigh = false;
function tickLoop() {
  clearTimeout(tickTimer);
  if (!state || state.phase !== "playing") return;
  tickHigh = !tickHigh;
  playTick(tickHigh);
  tickTimer = setTimeout(tickLoop, state.hurry ? 250 : 650);
}

// ---------------------------------------------------------------------------
// Screen Wake Lock: keep phones awake during a game.
// ---------------------------------------------------------------------------
let wakeLock = null;
async function wantWakeLock(on) {
  try {
    if (on && !wakeLock && "wakeLock" in navigator && document.visibilityState === "visible") {
      wakeLock = await navigator.wakeLock.request("screen");
      wakeLock.addEventListener("release", () => { wakeLock = null; });
    } else if (!on && wakeLock) {
      await wakeLock.release();
      wakeLock = null;
    }
  } catch (e) { /* not supported or denied; fine */ }
}

// ---------------------------------------------------------------------------
// Portrait only: show an overlay if the phone is sideways.
// (We check the device orientation, not the window size, so the on-screen
// keyboard doesn't trigger it.)
// ---------------------------------------------------------------------------
function checkOrientation() {
  let landscape = false;
  if (screen.orientation && screen.orientation.type) {
    landscape = screen.orientation.type.startsWith("landscape");
  } else if (typeof window.orientation === "number") {
    landscape = Math.abs(window.orientation) === 90;
  }
  // Desktop browsers report landscape too; only nag on touch devices.
  const touch = "ontouchstart" in window;
  show($("rotate"), landscape && touch);
}
window.addEventListener("orientationchange", checkOrientation);
window.addEventListener("resize", checkOrientation);
checkOrientation();

// ---------------------------------------------------------------------------
// Socket.IO connection
// ---------------------------------------------------------------------------
const socket = io({ transports: ["websocket", "polling"] });
let state = null;          // last state from the server
let shownPuzzleId = null;  // so we don't redraw (and reshuffle) the same puzzle

socket.on("connect", () => {
  // Reconnected? Ask for our old seat back.
  const room = localStorage.getItem("hp_room");
  if (room) socket.emit("resume", { token: TOKEN, code: room });
});

socket.on("resume_failed", () => {
  localStorage.removeItem("hp_room");
  state = null;
  render();
});

socket.on("state", (s) => {
  state = s;
  localStorage.setItem("hp_room", s.code);
  render();
});

socket.on("error_msg", (d) => toast(d.msg));

function leaveToLanding(msg) {
  localStorage.removeItem("hp_room");
  state = null;
  render();
  if (msg) toast(msg);
}
socket.on("kicked", (d) => leaveToLanding(d.msg));
socket.on("room_closed", (d) => leaveToLanding(d.msg));

socket.on("round_start", () => { /* state update follows and restarts ticking */ });

socket.on("hurry", () => {
  if (state) state.hurry = true;
  render();
});

socket.on("thrown", (d) => {
  playWhoosh();
  if (d.to === TOKEN && navigator.vibrate) navigator.vibrate(60);
});

socket.on("wrong", () => {
  playBuzz();
  if (navigator.vibrate) navigator.vibrate(120);
});

socket.on("explosion", () => {
  playExplosion();
  if (navigator.vibrate) {
    navigator.vibrate([400, 100, 600]);          // Android
  } else {
    const f = $("flash");                        // iPhone: red flash instead
    f.classList.remove("go");
    void f.offsetWidth;                          // restart the CSS animation
    f.classList.add("go");
  }
});

// ---------------------------------------------------------------------------
// Buttons on landing / lobby / game over
// ---------------------------------------------------------------------------
$("create-btn").onclick = () => {
  socket.emit("create_room", { token: TOKEN, name: savedName() });
};

$("join-btn").onclick = () => {
  const code = $("code").value.trim().toUpperCase();
  if (code.length !== 4) return toast("Room codes are 4 letters.");
  socket.emit("join_room", { token: TOKEN, name: savedName(), code });
};
$("code").addEventListener("keydown", (e) => { if (e.key === "Enter") $("join-btn").click(); });

$("start-btn").onclick = () => socket.emit("start_game");
$("again-btn").onclick = () => socket.emit("play_again");

function leave() {
  socket.emit("leave_room");
  leaveToLanding();
}
$("leave-btn").onclick = leave;
$("leave2-btn").onclick = leave;

// Re-grab the wake lock when coming back to the tab (browsers drop it).
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && state && state.phase !== "lobby") wantWakeLock(true);
});

// ---------------------------------------------------------------------------
// Rendering: turn `state` into what's on screen
// ---------------------------------------------------------------------------
function playerName(token) {
  if (!state) return "?";
  const p = state.players.find((x) => x.token === token);
  return p ? p.name : "?";
}

function render() {
  const inRoom = !!state;
  show($("landing"), !inRoom);
  show($("lobby"), inRoom && state.phase === "lobby");
  show($("game"), inRoom && state.phase !== "lobby");

  const holding = inRoom && state.phase === "playing" && state.holder === TOKEN;
  document.body.classList.toggle("holding", holding);
  document.body.classList.toggle("hurry", inRoom && state.hurry);

  // Ticking sound runs during play; stops otherwise.
  if (inRoom && state.phase === "playing") {
    if (!tickTimer) tickLoop();
  } else {
    clearTimeout(tickTimer);
    tickTimer = null;
  }

  wantWakeLock(inRoom && state.phase !== "lobby");

  // Explosion overlay (server keeps phase="exploding" for 3 seconds).
  show($("boom"), inRoom && state.phase === "exploding");
  if (inRoom && state.phase === "exploding") {
    const victim = state.players.find((p) => p.token === state.victim);
    const who = state.victim === TOKEN ? "YOU" : playerName(state.victim);
    let line = `${who} blew up!`;
    if (victim) line += victim.lives > 0 ? ` ${"❤️".repeat(victim.lives)} left` : " OUT!";
    $("boom-text").textContent = line;
  }

  if (!inRoom) { shownPuzzleId = null; return; }
  if (state.phase === "lobby") return renderLobby();
  renderGame(holding);
}

function renderLobby() {
  $("lobby-code").textContent = state.code;
  const list = $("lobby-players");
  list.replaceChildren();
  for (const p of state.players) {
    const li = el("li", null, p.name);
    if (p.token === state.host) li.append(el("span", "tag", "host"));
    if (p.token === TOKEN) li.append(el("span", "tag", "you"));
    if (!p.connected) li.append(el("span", "tag", "offline"));
    list.append(li);
  }
  const isHost = state.host === TOKEN;
  show($("start-btn"), isHost);
  $("start-btn").disabled = state.players.length < 2;
  $("start-btn").textContent = state.players.length < 2 ? "Need 2+ players" : "Start game";
  show($("lobby-wait"), !isHost);
}

function renderScoreboard() {
  const board = $("scoreboard");
  board.replaceChildren();
  board.append(el("div", "chip", `Round ${state.round}`));
  for (const p of state.players) {
    let text = p.name + " " + (p.lives > 0 ? "❤️".repeat(p.lives) : "💀");
    if (state.phase === "playing" && p.token === state.holder) text = "💣 " + text;
    const chip = el("div", "chip", text);
    if (p.lives <= 0) chip.classList.add("dead");
    if (!p.connected) chip.classList.add("offline");
    if (state.phase === "playing" && p.token === state.holder) chip.classList.add("has-bomb");
    board.append(chip);
  }
}

function renderGame(holding) {
  renderScoreboard();

  const over = state.phase === "gameover";
  show($("over-view"), over);
  show($("holder-view"), holding);
  show($("watcher-view"), !holding && !over);

  if (over) {
    const name = state.winner === TOKEN ? "YOU" : playerName(state.winner);
    $("over-text").textContent = state.winner ? `${name} win${state.winner === TOKEN ? "" : "s"}!` : "Nobody wins!";
    const isHost = state.host === TOKEN;
    show($("again-btn"), isHost);
    show($("over-wait"), !isHost);
    return;
  }

  if (!holding) {
    shownPuzzleId = null;
    const me = state.players.find((p) => p.token === TOKEN);
    let text;
    if (state.phase === "exploding") text = "💥";
    else text = `${playerName(state.holder)} has the bomb!`;
    if (me && me.lives <= 0) text += "\n(you're out, cheer them on)";
    $("watch-text").textContent = text;
    $("watch-bomb").classList.toggle("hurry", !!state.hurry);
    return;
  }

  // --- I'm holding the bomb ---
  const ps = state.puzzle_state;
  show($("puzzle-card"), ps === "solving");
  show($("armed-card"), ps === "armed");
  show($("locked-card"), ps === "locked");

  if (ps === "solving" && state.puzzle && state.puzzle.id !== shownPuzzleId) {
    drawPuzzle(state.puzzle);
  }
  if (ps === "armed") drawTargets();
  if (ps !== "solving") shownPuzzleId = null;
}

// Throw targets: every OTHER living, connected player.
function drawTargets() {
  const box = $("targets");
  box.replaceChildren();
  const targets = state.players.filter((p) => p.token !== TOKEN && p.lives > 0 && p.connected);
  if (targets.length === 0) box.append(el("div", "hint", "Nobody to throw to!"));
  for (const p of targets) {
    const b = el("button", null, "💣 " + p.name);
    b.onclick = () => {
      box.querySelectorAll("button").forEach((x) => (x.disabled = true));
      socket.emit("throw", { target: p.token });
    };
    box.append(b);
  }
}

// ---------------------------------------------------------------------------
// Drawing each puzzle type
// ---------------------------------------------------------------------------
function drawPuzzle(pz) {
  shownPuzzleId = pz.id;
  $("instruction").textContent = pz.instruction;

  // The top part (big word / arrow), if this type has one.
  const display = $("puzzle-display");
  display.replaceChildren();
  if (pz.type === "color") {
    const w = el("div", "color-word", pz.display.word);
    w.style.color = pz.display.ink;
    display.append(w);
  } else if (pz.type === "arrow") {
    const box = el("div", "arrow-box");
    // A fat arrow pointing right, rotated with CSS to the real direction.
    box.innerHTML =
      `<svg viewBox="0 0 100 100" class="dir-${pz.display.dir}">` +
      `<polygon points="5,35 55,35 55,12 95,50 55,88 55,65 5,65" fill="#ff7a1a"/></svg>`;
    box.append(el("div", "arrow-word", pz.display.word));
    display.append(box);
  }

  // The answer buttons. Positions were already shuffled by the server.
  const opts = $("options");
  opts.className = pz.layout;
  opts.replaceChildren();
  for (const o of pz.options) {
    const b = el("button", "opt", o.label);
    if (pz.type === "arrow") b.classList.add("arrow-opt");
    if (pz.type === "emoji") b.classList.add("emoji-opt");
    if (o.color) { b.classList.add("color-opt"); b.style.background = o.color; }
    if (o.scale) b.classList.add("s" + o.scale);
    b.onclick = () => {
      opts.querySelectorAll("button").forEach((x) => (x.disabled = true));
      socket.emit("answer", { puzzle_id: pz.id, choice: o.id });
    };
    opts.append(b);
  }
}

render();
