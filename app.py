"""
Hot Potato: a pass-the-bomb party game for phones.

Run it:   python app.py        (listens on 127.0.0.1:5077)

Big picture
-----------
* All game state lives in the `rooms` dict below (no database). Restarting
  the server ends every game.
* Phones talk to us over Socket.IO. They send small events ("answer",
  "throw", ...) and we push the whole room state back to each phone after
  anything changes (see `broadcast_state`). The phone just draws whatever
  state it gets: the server is the only source of truth.
* A background thread (`ticker`) runs 10 times a second and handles
  everything time-based: the fuse running out, the "hurry" warning,
  wrong-answer lockouts, the 3-second explosion pause, and deleting idle
  rooms.
* SECRET: the fuse length is stored in `room.fuse_end` and NEVER sent to a
  phone. Phones only learn "hurry" (less than 5 s left) and "boom".
"""

import os
import random
import secrets
import string
import threading
import time

from flask import Flask, request, send_from_directory
from flask_socketio import SocketIO, emit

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

    @property
    def connected(self):
        return self.sid is not None

    @property
    def alive(self):
        return self.lives > 0


class Room:
    def __init__(self, code, host_token):
        self.code = code
        self.host = host_token
        self.players = {}           # token -> Player, in join order (dicts keep order)
        self.phase = "lobby"        # lobby | playing | exploding | gameover
        self.round = 0
        self.holder = None          # token of whoever has the bomb
        self.winner = None          # token of the winner when phase == gameover
        self.last_victim = None     # token of whoever just exploded
        self.last_activity = time.monotonic()

        # --- secret timing (never sent to phones) ---
        self.fuse_end = 0.0         # time.monotonic() when the bomb goes off
        self.fuse_history = []      # every fuse length this game (for the test only)
        self.hurry = False          # have we already told phones to hurry?
        self.explode_until = 0.0    # when the explosion pause ends

        # --- the holder's puzzle ---
        self.used_keys = set()      # puzzle keys already shown this game
        self.puzzle = None          # full puzzle dict (includes the answer!)
        self.puzzle_id = None       # random id so stale answers are ignored
        self.puzzle_state = None    # solving | armed (solved, may throw) | locked
        self.lock_until = 0.0       # end of the wrong-answer lockout

    def living(self):
        return [p for p in self.players.values() if p.alive]

    def touch(self):
        self.last_activity = time.monotonic()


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

    NOTE: no timing information in here except the `hurry` flag.
    """
    me_holding = room.phase == "playing" and room.holder == player.token
    data = {
        "code": room.code,
        "phase": room.phase,
        "round": room.round,
        "you": player.token,
        "host": room.host,
        "holder": room.holder,
        "winner": room.winner,
        "victim": room.last_victim,
        "hurry": room.hurry and room.phase == "playing",
        "players": [
            {"token": p.token, "name": p.name, "lives": p.lives, "connected": p.connected}
            for p in room.players.values()
        ],
        "puzzle": None,
        "puzzle_state": None,
    }
    if me_holding:
        data["puzzle_state"] = room.puzzle_state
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


def give_new_puzzle(room):
    last_type = room.puzzle["type"] if room.puzzle else None
    room.puzzle = puzzles.make_puzzle(room.round, room.used_keys, last_type)
    room.puzzle_id = secrets.token_hex(4)
    room.puzzle_state = "solving"


# ---------------------------------------------------------------------------
# Game flow
# ---------------------------------------------------------------------------
def start_game(room):
    for p in room.players.values():
        p.lives = STARTING_LIVES
    room.round = 0
    room.winner = None
    room.last_victim = None
    room.used_keys = set()
    room.fuse_history = []
    room.puzzle = None
    start_round(room)


def start_round(room):
    room.round += 1
    room.phase = "playing"
    room.last_victim = None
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
    room.phase = "exploding"
    room.last_victim = victim.token
    room.explode_until = time.monotonic() + EXPLOSION_PAUSE
    room.puzzle = None
    room.puzzle_state = None
    emit_to_room(room, "explosion", {"victim": victim.token, "name": victim.name, "lives": victim.lives})
    broadcast_state(room)


def after_explosion(room):
    living = room.living()
    if len(living) <= 1:
        room.phase = "gameover"
        room.winner = living[0].token if living else None
        room.holder = None
        broadcast_state(room)
    else:
        start_round(room)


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
    elif room.phase == "exploding" and now >= room.explode_until:
        after_explosion(room)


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
        if room.phase not in ("lobby", "gameover"):
            return
        if len(room.players) < MIN_PLAYERS:
            return error("Need at least 2 players.")
        room.touch()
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
        room.touch()
        if data.get("choice") == room.puzzle["answer"]:
            room.puzzle_state = "armed"             # now they may throw
        else:
            room.puzzle_state = "locked"
            room.lock_until = time.monotonic() + WRONG_LOCKOUT
            emit("wrong", {})
        broadcast_state(room)


@socketio.on("throw")
def on_throw(data):
    data = data or {}
    with lock:
        room, player = current_player()
        if not player or room.phase != "playing" or room.holder != player.token:
            return
        if room.puzzle_state != "armed":
            return error("Solve the puzzle first!")
        target = room.players.get(data.get("target"))
        if not target or target is player or not target.alive or not target.connected:
            return error("You can't throw to them.")
        room.touch()
        room.holder = target.token
        give_new_puzzle(room)                       # the catcher starts solving right away
        emit_to_room(room, "thrown", {"from": player.token, "to": target.token})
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
