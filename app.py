"""
Hot Potato: a pass-the-bomb party game for phones.

Run it:   python app.py        (listens on 127.0.0.1:5077)

Big picture
-----------
* All game state lives in the `rooms` dict below (no database). Restarting
  the server ends every game.
* Phones talk to us over Socket.IO. They send small events ("answer",
  "throw", "haunt", ...) and we push the whole room state back to each phone
  after anything changes (see `broadcast_state`). The phone just draws
  whatever state it gets: the server is the only source of truth.
* A background thread (`ticker`) runs 10 times a second and handles
  everything time-based: the fuse running out, the "hurry" warning,
  wrong-answer lockouts, Freeze wearing off, the 3-second explosion pause,
  and deleting idle rooms.
* SECRET: the fuse length is stored in `room.fuse_end` and NEVER sent to a
  phone. Phones only learn "hurry" (less than 5 s left) and "boom".

Extra rules on top of the basic game
------------------------------------
* Throws: solve FAST (within FAST_SOLVE_SECONDS) and you pick who gets the
  bomb, even the person who just threw it to you. Solve slowly and fate
  picks a random player for you, but never the one who threw it to you
  (unless only 2 players are left). See `pick_slow_target`.
* Power-ups: 3 correct answers in a row earns one (max 2 held).
  Reflect bounces the next bomb thrown at you; Freeze and Hot Hands are
  "loaded" by the holder and hit whoever catches the next throw.
* Ghosts: players with no lives left can haunt the holder (shake the
  screen, shuffle the buttons, fake explosion). Haunts never change what
  the right answer is.
* Awards: the server keeps stats during a game and hands out awards at the
  end (see `compute_awards`).

Game modes
----------
A room plays either Hot Potato (everything in this file) or Cyber Hack
(cyberhack.py). The host picks the mode in the lobby or on the game-over
screen. Rooms, the lobby, joining and reconnecting are shared by both
modes; this file just hands Cyber Hack's taps and ticks over to the
room's `CyberGame` (see "Cyber Hack glue" below).
"""

import math
import os
import random
import secrets
import string
import threading
import time

from flask import Flask, request, send_from_directory
from flask_socketio import SocketIO, emit

import cyberhack
import puzzles

# ---------------------------------------------------------------------------
# Settings (the test script shrinks the timings so a whole game is quick)
# ---------------------------------------------------------------------------
HOST = "127.0.0.1"                                  # Tailscale Funnel is the public door
PORT = int(os.environ.get("HOTPOTATO_PORT", "5077"))

STARTING_LIVES = 3
MIN_PLAYERS, MAX_PLAYERS = 2, 8
FUSE_MIN, FUSE_MAX = 15.0, 35.0     # seconds, picked at random each round
HURRY_AT = 5.0                      # tell phones to tick faster in the last 5 s
WRONG_LOCKOUT = 1.5                 # seconds of punishment for a wrong answer
EXPLOSION_PAUSE = 3.0               # how long everyone stares at the explosion
ROOM_IDLE_LIMIT = 30 * 60           # delete rooms nobody touched for 30 minutes
TICK_INTERVAL = 0.1                 # how often the background ticker runs

FAST_SOLVE_SECONDS = 2.5            # solve faster than this = you choose the target

STREAK_FOR_POWERUP = 3              # correct answers in a row to earn a power-up
MAX_POWERUPS = 2                    # most power-ups one player can hold
FREEZE_SECONDS = 2.0                # Freeze: catcher can't answer for this long
HOT_HANDS_SOLVES = 2                # Hot Hands: catcher must solve this many in a row
POWERUPS = ["reflect", "freeze", "hothands"]
LOADABLE = ["freeze", "hothands"]   # the ones you tap before throwing (Reflect is automatic)

HAUNT_COOLDOWN = 8.0                # seconds between one ghost's haunts (shared by all 3)
HAUNTS = ["shake", "shuffle", "fakeboom"]

MODES = ["hotpotato", "cyberhack"]   # 💣 Hot Potato / 💻 Cyber Hack

# Room codes: uppercase letters without the confusing ones (O looks like 0,
# I looks like 1 or L). We never use digits.
CODE_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ"

# ---------------------------------------------------------------------------
# Flask + Socket.IO setup
# ---------------------------------------------------------------------------
app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0   # phones always fetch fresh JS after an update

# cors_allowed_origins="*": Tailscale Funnel sits in front of us and the
# browser's Origin header is the public ts.net URL, so accept any origin.
socketio = SocketIO(app, async_mode="threading", cors_allowed_origins="*")

# One lock protects all game state. Socket.IO handlers and the ticker run in
# different threads, so every read/write of `rooms` happens inside `with lock`.
lock = threading.RLock()


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------
class Player:
    def __init__(self, token, name):
        self.token = token          # random secret the phone keeps in localStorage
        self.name = name
        self.sid = None             # current Socket.IO connection id (changes on reconnect)
        self.lives = STARTING_LIVES
        self.streak = 0             # correct answers in a row (across turns)
        self.powerups = []          # e.g. ["reflect", "freeze"], at most MAX_POWERUPS
        self.haunt_ready_at = 0.0   # ghosts: when the next haunt is allowed

    @property
    def connected(self):
        return self.sid is not None

    @property
    def alive(self):
        return self.lives > 0


def new_stats():
    """Per-player numbers for the end-of-game awards."""
    return {
        "throws": 0,            # bombs this player threw (fast or slow)
        "throws_at": {},        # target token -> how many times they threw at them
        "booms": 0,             # explosions while holding
        "haunts": 0,            # haunts used as a ghost
        "best_streak": 0,       # longest run of correct answers
        "fastest": None,        # fastest correct solve, in seconds
    }


class Room:
    def __init__(self, code, host_token):
        self.code = code
        self.host = host_token
        self.players = {}           # token -> Player, in join order (dicts keep order)
        self.mode = "hotpotato"     # hotpotato | cyberhack (host picks in the lobby)
        self.cyber = None           # the CyberGame while playing Cyber Hack
        # Hot Potato phases: lobby | playing | exploding | gameover
        # Cyber Hack phases: lobby | hacking | results
        self.phase = "lobby"
        self.round = 0
        self.holder = None          # token of whoever has the bomb
        self.prev_thrower = None    # token of whoever threw it to the holder (None at round start)
        self.winner = None          # token of the winner when phase == gameover
        self.last_victim = None     # token of whoever just exploded
        self.last_activity = time.monotonic()
        self.stats = {}             # token -> new_stats(), reset each game
        self.awards = None          # list of award cards once the game is over

        # --- secret timing (never sent to phones) ---
        self.fuse_end = 0.0         # time.monotonic() when the bomb goes off
        self.fuse_history = []      # every fuse length this game (for the test only)
        self.hurry = False          # have we already told phones to hurry?
        self.explode_until = 0.0    # when the explosion pause ends

        # --- the holder's puzzle ---
        self.used_keys = set()      # puzzle keys already shown this game
        self.puzzle = None          # full puzzle dict (includes the answer!)
        self.puzzle_id = None       # random id so stale answers are ignored
        self.puzzle_state = None    # solving | armed (solved FAST, may choose) | locked
        self.puzzle_sent_at = 0.0   # when the solve clock started (for fast/slow)
        self.lock_until = 0.0       # end of the wrong-answer lockout

        # --- power-up effects on the current holder ---
        self.loaded = []            # power-ups the holder loaded onto their next throw
        self.frozen_until = 0.0     # Freeze: holder can't answer before this
        self.freeze_pending = False # tell phones when the freeze wears off
        self.solves_needed = 1      # Hot Hands makes this 2
        self.solves_left = 1        # how many more correct answers before a throw

    def living(self):
        return [p for p in self.players.values() if p.alive]

    def touch(self):
        self.last_activity = time.monotonic()

    def stat(self, token):
        return self.stats.setdefault(token, new_stats())


rooms = {}          # code -> Room
sid_index = {}      # socket sid -> (room code, player token), to find players fast


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def new_room_code():
    while True:
        code = "".join(random.choice(CODE_LETTERS) for _ in range(4))
        if code not in rooms:
            return code


def clean_name(raw):
    name = " ".join(str(raw or "").split())[:16]     # trim spaces, max 16 chars
    return name or "Player"


def clean_token(raw):
    token = str(raw or "")
    ok = 8 <= len(token) <= 64 and all(c in string.ascii_letters + string.digits + "-_" for c in token)
    return token if ok else None


def current_player():
    """(room, player) for the socket that sent the current event, or (None, None)."""
    entry = sid_index.get(request.sid)
    if not entry:
        return None, None
    room = rooms.get(entry[0])
    if not room:
        return None, None
    return room, room.players.get(entry[1])


def bind_socket(room, player):
    """Attach this socket to a player's seat (used for join AND reconnect)."""
    # If the seat was open on another tab/phone, that old socket loses it.
    if player.sid and player.sid != request.sid:
        sid_index.pop(player.sid, None)
        socketio.emit("kicked", {"msg": "You opened this game somewhere else."}, to=player.sid)
    player.sid = request.sid
    sid_index[request.sid] = (room.code, player.token)
    room.touch()


def state_for(room, player):
    """Everything one phone needs to draw its screen. Personalised per player.

    NOTE: no timing information in here except the `hurry` and `frozen` flags.
    """
    me_holding = room.phase == "playing" and room.holder == player.token
    data = {
        "code": room.code,
        "mode": room.mode,
        "phase": room.phase,
        "round": room.round,
        "you": player.token,
        "host": room.host,
        "holder": room.holder,
        "prev_thrower": room.prev_thrower,
        "winner": room.winner,
        "victim": room.last_victim,
        "hurry": room.hurry and room.phase == "playing",
        "players": [
            {"token": p.token, "name": p.name, "lives": p.lives, "connected": p.connected,
             "powerups": len(p.powerups)}
            for p in room.players.values()
        ],
        "powerups": list(player.powerups),      # only your own, by name
        "streak": player.streak,
        "puzzle": None,
        "puzzle_state": None,
        "loaded": [],
        "frozen": False,
        "solves_left": 0,
        "awards": room.awards if room.phase == "gameover" else None,
    }
    # Cyber Hack data while a Cyber Hack game or its results are on screen
    # (even if the host already picked 💣 for the next game).
    if room.cyber and room.phase in ("hacking", "results"):
        connected = {p.token: p.connected for p in room.players.values()}
        data["cyber"] = room.cyber.state_for(player.token, connected)
    if me_holding:
        data["puzzle_state"] = room.puzzle_state
        data["loaded"] = list(room.loaded)
        data["frozen"] = time.monotonic() < room.frozen_until
        data["solves_left"] = room.solves_left
        if room.puzzle_state == "solving" and room.puzzle:
            data["puzzle"] = puzzles.public_view(room.puzzle, room.puzzle_id)
    return data


def broadcast_state(room):
    for p in room.players.values():
        if p.sid:
            socketio.emit("state", state_for(room, p), to=p.sid)


def emit_to_room(room, event, data=None):
    for p in room.players.values():
        if p.sid:
            socketio.emit(event, data or {}, to=p.sid)


def emit_to_player(player, event, data=None):
    if player and player.sid:
        socketio.emit(event, data or {}, to=player.sid)


def give_new_puzzle(room):
    last_type = room.puzzle["type"] if room.puzzle else None
    room.puzzle = puzzles.make_puzzle(room.round, room.used_keys, last_type)
    room.puzzle_id = secrets.token_hex(4)
    room.puzzle_state = "solving"
    # The solve clock starts when the puzzle is sent, or when a Freeze ends
    # (it wouldn't be fair to count time you weren't allowed to answer).
    room.puzzle_sent_at = max(time.monotonic(), room.frozen_until)


def random_powerup():
    """Which power-up a streak earns. (The test swaps this out.)"""
    return random.choice(POWERUPS)


# ---------------------------------------------------------------------------
# Throw rules
# ---------------------------------------------------------------------------
def throw_candidates(room, holder_token):
    """Everyone the holder could throw to: other living, connected players."""
    return [p for p in room.players.values()
            if p.alive and p.connected and p.token != holder_token]


def pick_slow_target(room, holder_token):
    """Slow solve: fate picks the target for you.

    Random living player, but NOT whoever just threw it to you, unless only
    2 players are alive (then there's only one choice anyway). At round
    start there's no previous thrower, so nobody is excluded.

    Returns (target Player or None, list of tokens fate picked from).
    """
    candidates = throw_candidates(room, holder_token)
    if len(room.living()) > 2 and room.prev_thrower:
        no_throw_back = [p for p in candidates if p.token != room.prev_thrower]
        # If the only other player is offline, throwing back beats getting stuck.
        candidates = no_throw_back or candidates
    if not candidates:
        return None, []
    return random.choice(candidates), [p.token for p in candidates]


def do_throw(room, thrower, target, mode, candidates=None):
    """Move the bomb from `thrower` to `target`.

    mode: "fast" (holder chose) or "slow" (fate chose).
    Handles Reflect and the Freeze / Hot Hands the thrower loaded.
    """
    loaded, room.loaded = room.loaded, []
    stats = room.stat(thrower.token)
    stats["throws"] += 1
    stats["throws_at"][target.token] = stats["throws_at"].get(target.token, 0) + 1

    # Reflect: the bomb bounces straight back to the thrower (throw-back rule
    # ignored). We only check the TARGET's mirror, never the thrower's, so a
    # reflected bomb can't be reflected again: no infinite ping-pong.
    reflected = "reflect" in target.powerups
    if reflected:
        target.powerups.remove("reflect")
        catcher = thrower
        room.prev_thrower = target.token          # the reflector "threw" it back
    else:
        catcher = target
        room.prev_thrower = thrower.token

    # Loaded power-ups hit whoever ends up catching it (so a Reflect sends
    # your own Freeze back at you).
    room.holder = catcher.token
    room.frozen_until = time.monotonic() + FREEZE_SECONDS if "freeze" in loaded else 0.0
    room.freeze_pending = "freeze" in loaded
    room.solves_needed = HOT_HANDS_SOLVES if "hothands" in loaded else 1
    room.solves_left = room.solves_needed
    give_new_puzzle(room)                       # the catcher starts solving right away

    emit_to_room(room, "thrown", {
        "from": thrower.token,
        "to": catcher.token,                    # who has it now
        "aimed": target.token,                  # who it was thrown at
        "mode": mode,
        "reflected": reflected,
        "effects": loaded,
        "candidates": candidates or [],         # for the "fate is spinning" animation
    })
    broadcast_state(room)


# ---------------------------------------------------------------------------
# Game flow
# ---------------------------------------------------------------------------
def start_game(room):
    for p in room.players.values():
        p.lives = STARTING_LIVES
        p.streak = 0
        p.powerups = []                         # power-ups don't carry into a new game
        p.haunt_ready_at = 0.0
    room.stats = {t: new_stats() for t in room.players}
    room.awards = None
    room.round = 0
    room.winner = None
    room.last_victim = None
    room.used_keys = set()
    room.fuse_history = []
    room.puzzle = None
    start_round(room)


def reset_holder_effects(room):
    room.loaded = []
    room.frozen_until = 0.0
    room.freeze_pending = False
    room.solves_needed = room.solves_left = 1


def start_round(room):
    room.round += 1
    room.phase = "playing"
    room.last_victim = None
    room.prev_thrower = None                    # nobody threw it yet this round
    reset_holder_effects(room)
    # Prefer a connected player as the first holder.
    living = room.living()
    online = [p for p in living if p.connected] or living
    room.holder = random.choice(online).token
    fuse = random.uniform(FUSE_MIN, FUSE_MAX)
    room.fuse_history.append(fuse)
    room.fuse_end = time.monotonic() + fuse        # secret!
    room.hurry = False
    give_new_puzzle(room)
    emit_to_room(room, "round_start", {"round": room.round})
    broadcast_state(room)


def explode(room):
    victim = room.players[room.holder]
    victim.lives -= 1
    victim.streak = 0                           # exploding ends your streak
    room.stat(victim.token)["booms"] += 1
    room.phase = "exploding"
    room.last_victim = victim.token
    room.explode_until = time.monotonic() + EXPLOSION_PAUSE
    room.puzzle = None
    room.puzzle_state = None
    reset_holder_effects(room)                  # loaded power-ups go up in smoke too
    emit_to_room(room, "explosion", {"victim": victim.token, "name": victim.name, "lives": victim.lives})
    broadcast_state(room)


def after_explosion(room):
    living = room.living()
    if len(living) <= 1:
        room.phase = "gameover"
        room.winner = living[0].token if living else None
        room.holder = None
        room.awards = compute_awards(room)
        broadcast_state(room)
    else:
        start_round(room)


# ---------------------------------------------------------------------------
# End-of-game awards
# ---------------------------------------------------------------------------
def award(icon, title, winners, detail):
    return {"icon": icon, "title": title, "winners": winners, "detail": detail}


def compute_awards(room):
    """Turn room.stats into a list of award cards. Ties list every tied name.

    An award nobody earned (e.g. no ghost ever haunted) is skipped.
    """
    def name(token):
        return room.players[token].name if token in room.players else "?"

    def plural(n, word):
        return f"{n} {word}{'' if n == 1 else 's'}"

    def most(key):
        """(names of the top players, top value) for a numeric stat, or None if 0."""
        values = {t: s[key] for t, s in room.stats.items()}
        top = max(values.values(), default=0)
        if top <= 0:
            return None
        return [name(t) for t, v in values.items() if v == top], top

    cards = []

    # Fastest single correct solve (rounded to 1/100 s so near-ties count as ties).
    times = {t: round(s["fastest"], 2) for t, s in room.stats.items() if s["fastest"] is not None}
    if times:
        best = min(times.values())
        cards.append(award("⚡", "Fastest Hands",
                           [name(t) for t, v in times.items() if v == best], f"{best:.2f}s"))

    result = most("throws")
    if result:
        cards.append(award("🎯", "Most Throws", result[0], plural(result[1], "throw")))

    # Most throws at ONE specific person.
    pairs = [(t, target, n) for t, s in room.stats.items() for target, n in s["throws_at"].items()]
    if pairs:
        top = max(n for _, _, n in pairs)
        cards.append(award("🗡️", "Biggest Betrayer",
                           [f"{name(t)} to {name(target)}" for t, target, n in pairs if n == top],
                           plural(top, "throw")))

    result = most("booms")
    if result:
        cards.append(award("💀", "Unlucky", result[0], plural(result[1], "explosion")))

    result = most("haunts")
    if result:
        cards.append(award("👻", "Most Annoying Ghost", result[0], plural(result[1], "haunt")))

    result = most("best_streak")
    if result:
        cards.append(award("🧠", "Big Brain", result[0], f"{result[1]} in a row"))

    return cards


# ---------------------------------------------------------------------------
# Background ticker
# ---------------------------------------------------------------------------
def ticker():
    """Runs forever in the background, 10x per second."""
    while True:
        socketio.sleep(TICK_INTERVAL)
        now = time.monotonic()
        with lock:
            for code, room in list(rooms.items()):
                try:
                    tick_room(room, now)
                except Exception as exc:          # never let one room kill the ticker
                    print(f"[ticker] room {code}: {exc!r}")
                if now - room.last_activity > ROOM_IDLE_LIMIT:
                    print(f"[cleanup] deleting idle room {code}")
                    emit_to_room(room, "room_closed", {"msg": "Room closed after 30 idle minutes."})
                    for p in room.players.values():
                        sid_index.pop(p.sid, None)
                    del rooms[code]


def tick_room(room, now):
    if room.phase == "playing":
        if now >= room.fuse_end:
            explode(room)
            return
        if not room.hurry and room.fuse_end - now <= HURRY_AT:
            room.hurry = True
            emit_to_room(room, "hurry")           # no numbers, just "hurry!"
        if room.puzzle_state == "locked" and now >= room.lock_until:
            give_new_puzzle(room)
            broadcast_state(room)
        if room.freeze_pending and now >= room.frozen_until:
            room.freeze_pending = False           # ice melted: let the phone know
            broadcast_state(room)
    elif room.phase == "exploding" and now >= room.explode_until:
        after_explosion(room)
    elif room.phase == "hacking" and room.cyber:
        if room.cyber.tick(now):
            if room.cyber.over:
                room.phase = "results"
            broadcast_state(room)


_ticker_started = False


def start_ticker():
    global _ticker_started
    with lock:
        if not _ticker_started:
            _ticker_started = True
            socketio.start_background_task(ticker)


# ---------------------------------------------------------------------------
# HTTP route: the single page
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


# ---------------------------------------------------------------------------
# Socket.IO events from phones
# ---------------------------------------------------------------------------
def error(msg):
    emit("error_msg", {"msg": msg})


@socketio.on("create_room")
def on_create_room(data):
    data = data or {}
    token = clean_token(data.get("token"))
    if not token:
        return error("Bad token, try refreshing.")
    with lock:
        code = new_room_code()
        room = Room(code, token)
        player = Player(token, clean_name(data.get("name")))
        room.players[token] = player
        rooms[code] = room
        bind_socket(room, player)
        print(f"[room] {code} created by {player.name}")
        broadcast_state(room)


@socketio.on("join_room")
def on_join_room(data):
    data = data or {}
    token = clean_token(data.get("token"))
    code = str(data.get("code", "")).strip().upper()
    if not token:
        return error("Bad token, try refreshing.")
    with lock:
        room = rooms.get(code)
        if not room:
            return error(f"No room called {code or '????'}.")
        player = room.players.get(token)
        if player:                                  # already have a seat: just rejoin
            player.name = clean_name(data.get("name")) if room.phase == "lobby" else player.name
        else:
            if room.phase != "lobby":
                return error("That game already started. Wait for the next one!")
            if len(room.players) >= MAX_PLAYERS:
                return error("Room is full (8 players).")
            player = Player(token, clean_name(data.get("name")))
            room.players[token] = player
        bind_socket(room, player)
        broadcast_state(room)


@socketio.on("resume")
def on_resume(data):
    """Phone reconnected (refresh, network blip): put it back in its seat."""
    data = data or {}
    token = clean_token(data.get("token"))
    code = str(data.get("code", "")).strip().upper()
    with lock:
        room = rooms.get(code)
        player = room.players.get(token) if (room and token) else None
        if not player:
            emit("resume_failed", {})
            return
        bind_socket(room, player)
        broadcast_state(room)


@socketio.on("leave_room")
def on_leave_room(_data=None):
    with lock:
        room, player = current_player()
        if not player:
            return
        sid_index.pop(request.sid, None)
        if room.phase == "lobby":
            del room.players[player.token]          # free the seat
            if not room.players:
                del rooms[room.code]
                return
            if room.host == player.token:           # hand host to the next player
                room.host = next(iter(room.players))
        else:
            player.sid = None                       # mid-game: keep the seat (and lives)
        room.touch()
        broadcast_state(room)


@socketio.on("start_game")
def on_start_game(_data=None):
    with lock:
        room, player = current_player()
        if not player or room.host != player.token:
            return error("Only the host can start.")
        if room.phase not in ("lobby", "gameover", "results"):
            return
        if len(room.players) < MIN_PLAYERS:
            return error("Need at least 2 players.")
        room.touch()
        if room.mode == "cyberhack":
            start_cyber(room)
        else:
            room.cyber = None
            start_game(room)


# "Play again" is the same as start for the host.
socketio.on_event("play_again", on_start_game)


@socketio.on("answer")
def on_answer(data):
    data = data or {}
    with lock:
        room, player = current_player()
        if not player or room.phase != "playing" or room.holder != player.token:
            return
        if room.puzzle_state != "solving" or data.get("puzzle_id") != room.puzzle_id:
            return                                  # stale tap from an old puzzle
        now = time.monotonic()
        if now < room.frozen_until:
            return                                  # frozen: taps don't count
        room.touch()
        stats = room.stat(player.token)

        if data.get("choice") != room.puzzle["answer"]:
            # Wrong: lockout, streak gone, Hot Hands count starts over.
            player.streak = 0
            room.solves_left = room.solves_needed
            room.puzzle_state = "locked"
            room.lock_until = now + WRONG_LOCKOUT
            emit("wrong", {})
            broadcast_state(room)
            return

        # --- correct! ---
        solve_time = now - room.puzzle_sent_at
        if stats["fastest"] is None or solve_time < stats["fastest"]:
            stats["fastest"] = solve_time
        player.streak += 1
        stats["best_streak"] = max(stats["best_streak"], player.streak)
        if player.streak % STREAK_FOR_POWERUP == 0 and len(player.powerups) < MAX_POWERUPS:
            kind = random_powerup()
            player.powerups.append(kind)
            emit("powerup", {"kind": kind})

        room.solves_left -= 1
        if room.solves_left > 0:                    # Hot Hands: solve another one first
            give_new_puzzle(room)
            broadcast_state(room)
            return

        if solve_time <= FAST_SOLVE_SECONDS:
            room.puzzle_state = "armed"             # fast: you choose who gets it
            emit("fast", {})
            broadcast_state(room)
            return

        # Slow: fate decides.
        target, candidates = pick_slow_target(room, player.token)
        if target:
            do_throw(room, player, target, "slow", candidates)
        else:                                       # nobody to throw to: keep solving
            give_new_puzzle(room)
            broadcast_state(room)


@socketio.on("throw")
def on_throw(data):
    """Fast solvers pick a target: any other living player, even the one who
    just threw it to them."""
    data = data or {}
    with lock:
        room, player = current_player()
        if not player or room.phase != "playing" or room.holder != player.token:
            return
        if room.puzzle_state != "armed":
            return error("Solve the puzzle first!")
        target = room.players.get(data.get("target"))
        if not target or target not in throw_candidates(room, player.token):
            return error("You can't throw to them.")
        room.touch()
        do_throw(room, player, target, "fast")


@socketio.on("use_powerup")
def on_use_powerup(data):
    """Load Freeze or Hot Hands onto your next throw (only while holding)."""
    data = data or {}
    kind = data.get("kind")
    with lock:
        room, player = current_player()
        if not player or room.phase != "playing" or room.holder != player.token:
            return error("You can only use power-ups while holding the bomb.")
        if kind not in LOADABLE:
            return error("That one works by itself.")
        if kind not in player.powerups:
            return error("You don't have that power-up.")
        if kind in room.loaded:
            return error("Already loaded!")
        room.touch()
        player.powerups.remove(kind)
        room.loaded.append(kind)
        broadcast_state(room)


@socketio.on("haunt")
def on_haunt(data):
    """A ghost (no lives left) messes with the current holder.

    None of these touch room.puzzle["answer"]: Shuffle only reorders the
    buttons, the others are purely visual on the holder's phone.
    """
    data = data or {}
    kind = data.get("kind")
    with lock:
        room, player = current_player()
        if not player or room.phase != "playing" or player.alive:
            return
        if kind not in HAUNTS:
            return
        now = time.monotonic()
        if now < player.haunt_ready_at:
            return error("Your ghost powers are recharging…")
        holder = room.players.get(room.holder)
        if not holder:
            return
        room.touch()
        player.haunt_ready_at = now + HAUNT_COOLDOWN
        room.stat(player.token)["haunts"] += 1
        if kind == "shuffle" and room.puzzle_state == "solving" and room.puzzle:
            puzzles.shuffle_options(room.puzzle)
            broadcast_state(room)
        emit_to_player(holder, "haunted", {"kind": kind, "ghost": player.token, "name": player.name})
        # Whole seconds, so the phone can draw its cooldown ring.
        emit("haunt_ok", {"kind": kind, "cooldown": math.ceil(HAUNT_COOLDOWN)})


@socketio.on("set_mode")
def on_set_mode(data):
    """Host picks 💣 Hot Potato or 💻 Cyber Hack (lobby or game-over screen)."""
    data = data or {}
    with lock:
        room, player = current_player()
        if not player or room.host != player.token:
            return error("Only the host can pick the mode.")
        if room.phase not in ("lobby", "gameover", "results") or data.get("mode") not in MODES:
            return
        room.touch()
        room.mode = data["mode"]
        broadcast_state(room)


# ---------------------------------------------------------------------------
# Cyber Hack glue: the game itself lives in cyberhack.py
# ---------------------------------------------------------------------------
def start_cyber(room):
    def notify(event, tokens, payload):
        # tokens=None means "everyone in the room"
        if tokens is None:
            emit_to_room(room, event, payload)
        else:
            for token in tokens:
                emit_to_player(room.players.get(token), event, payload)

    room.phase = "hacking"
    room.holder = room.winner = None
    room.cyber = cyberhack.CyberGame([(p.token, p.name) for p in room.players.values()], notify)
    broadcast_state(room)


@socketio.on("cy_answer")
def on_cy_answer(data):
    data = data or {}
    with lock:
        room, player = current_player()
        if not player or room.phase != "hacking" or not room.cyber:
            return
        room.touch()
        room.cyber.answer(player.token, data.get("puzzle_id"), data.get("choice"))
        broadcast_state(room)


@socketio.on("cy_hack")
def on_cy_hack(data):
    data = data or {}
    with lock:
        room, player = current_player()
        if not player or room.phase != "hacking" or not room.cyber:
            return
        room.touch()
        problem = room.cyber.start_hack(player.token, data.get("target"))
        if problem:
            return error(problem)
        broadcast_state(room)


@socketio.on("disconnect")
def on_disconnect(*_args):
    with lock:
        entry = sid_index.pop(request.sid, None)
        if not entry:
            return
        room = rooms.get(entry[0])
        player = room.players.get(entry[1]) if room else None
        if player and player.sid == request.sid:
            player.sid = None                       # seat stays; they can resume
            broadcast_state(room)


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    start_ticker()
    print(f"Hot Potato listening on http://{HOST}:{PORT}")
    # allow_unsafe_werkzeug: Flask-SocketIO's built-in threading server is
    # Werkzeug. That's fine for a few friends behind Tailscale.
    socketio.run(app, host=HOST, port=PORT, allow_unsafe_werkzeug=True)
