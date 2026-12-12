"""
Tests for Hot Potato. Run:   python test_game.py

Needs the dev requirements:  pip install -r requirements-dev.txt

What it checks
  1. Every hand-written list in puzzles.py is big enough and has no obvious
     mistakes (duplicates, an answer that is also a decoy, ...).
  2. Every puzzle generator, 200 times each, produces exactly ONE correct
     answer (re-checked independently from the puzzle's meaning).
  3. Unit tests: the slow-throw rules (never back to whoever threw it to
     you, unless only 2 are alive), the ghost Shuffle haunt never changing
     the answer, and award ties.
  4. Full games: 3 fake phones connect over real Socket.IO and play until
     someone wins (with a reconnect in the middle). They keep playing new
     games until we've seen a ghost haunt, fast AND slow throws, power-ups
     earned and used (Reflect, Freeze, Hot Hands) and the awards. Then we
     assert the fuse length never shows up in anything sent to a phone.
  5. Room codes avoid confusing letters, and idle rooms get deleted.
  6. Cyber Hack: every hand-written list, 200 generations of each cyber
     puzzle type (exactly one correct answer, re-checked independently),
     the game rules as unit tests (locked players can't be targeted, one
     hack at a time, the 20 s same-target cooldown, money never negative,
     bounty, final-minute double...), and full 3-player games over Socket.IO
     with a short test-only timer.
"""

import json
import math
import random
import socket
import threading
import time

import socketio as sio_client      # the python-socketio CLIENT

import app as server
import puzzles

GENERATIONS = 200
failures = []


def check(cond, msg):
    if not cond:
        failures.append(msg)
        print("  FAIL:", msg)


# ---------------------------------------------------------------------------
# 1. Content lists
# ---------------------------------------------------------------------------
def test_content_lists():
    print("[1] checking hand-written lists")
    check(len(puzzles.REAL_SIZES) >= 25, "need 25+ size items")
    check(len(puzzles.EMOJI_PAIRS) >= 25, "need 25+ emoji pairs")
    check(len(puzzles.SPELLING_WORDS) >= 25, "need 25+ spelling words")
    check(len(puzzles.NOT_RULES) >= 25, "need 25+ not-the-rule entries")
    check(len(puzzles.ODD_RHYMES) >= 25, "need 25+ odd-rhyme entries")

    # Size names must be unique (dict keys are) and real sizes must all differ.
    sizes = list(puzzles.REAL_SIZES.values())
    check(len(set(sizes)) == len(sizes), "two size items have the same real size")

    for a, b in puzzles.EMOJI_PAIRS:
        check(a != b, f"emoji pair {a}{b} is the same emoji twice")
        check("️" not in a + b, f"emoji pair {a}{b} uses a variation selector")
    keys = ["".join(sorted(p)) for p in puzzles.EMOJI_PAIRS]
    check(len(set(keys)) == len(keys), "duplicate emoji pair")

    for word, wrongs in puzzles.SPELLING_WORDS.items():
        check(len(wrongs) == 3, f"spelling '{word}' needs exactly 3 wrong spellings")
        check(len(set(wrongs)) == 3, f"spelling '{word}' has a repeated wrong spelling")
        check(word not in wrongs, f"spelling '{word}' lists itself as wrong")
        check(all(w.lower() != word.lower() for w in wrongs), f"spelling '{word}' case-only variant")

    rules = [e["rule"] for e in puzzles.NOT_RULES]
    check(len(set(rules)) == len(rules), "duplicate not-the-rule rule")
    for e in puzzles.NOT_RULES:
        yes, no = set(e["yes"]), set(e["no"])
        check(len(e["yes"]) >= 3 and len(yes) == len(e["yes"]), f"rule '{e['rule']}' needs 3+ unique yes items")
        check(len(no) >= 1 and len(no) == len(e["no"]), f"rule '{e['rule']}' needs 1+ unique no items")
        check(not (yes & no), f"rule '{e['rule']}' has an item in both yes and no: {yes & no}")

    anchors = [e["rhymes"][0] + ":" + ",".join(e["odd"]) for e in puzzles.ODD_RHYMES]
    check(len(set(anchors)) == len(anchors), "duplicate odd-rhyme entry")
    for e in puzzles.ODD_RHYMES:
        r, o = set(e["rhymes"]), set(e["odd"])
        check(len(e["rhymes"]) >= 3 and len(r) == len(e["rhymes"]), f"rhyme '{e['rhymes'][0]}' needs 3+ unique rhymes")
        check(len(o) >= 1 and len(o) == len(e["odd"]), f"rhyme '{e['rhymes'][0]}' needs 1+ unique odd words")
        check(not (r & o), f"rhyme '{e['rhymes'][0]}' has a word in both lists: {r & o}")


# ---------------------------------------------------------------------------
# 2. Every generator: exactly one correct answer
# ---------------------------------------------------------------------------
def correct_options(p):
    """Independently work out which option ids are correct for puzzle p."""
    opts = p["options"]
    t = p["type"]
    if t == "color":
        word = p["display"]["word"]
        ink = next(n for n, h in puzzles.COLORS.items() if h == p["display"]["ink"])
        want = ink if "INK" in p["instruction"] else word
        return [o["id"] for o in opts if o["label"] == want]
    if t == "arrow":
        want = p["display"]["dir"] if "ARROW" in p["instruction"] else p["display"]["word"].lower()
        return [o["id"] for o in opts if o["id"] == want]
    if t == "size":
        real = {o["id"]: puzzles.REAL_SIZES[o["label"]] for o in opts}
        # neighbors must be at least 4x apart, otherwise "biggest" is debatable
        vals = sorted(real.values())
        for a, b in zip(vals, vals[1:]):
            check(b / a >= 4 - 1e-9, f"size items too close: {a} vs {b}")
        target = max(vals) if "BIGGEST" in p["instruction"] else min(vals)
        winners = [i for i, v in real.items() if v == target]
        # the biggest-drawn word must never be the answer (that's the trap)
        biggest_drawn = max(opts, key=lambda o: o["scale"])
        check(biggest_drawn["id"] not in winners, "size: biggest-drawn word is the answer")
        return winners
    if t == "emoji":
        labels = [o["label"] for o in opts]
        counts = {l: labels.count(l) for l in labels}
        check(sorted(counts.values()) == [1, 15], f"emoji grid not 15+1: {counts}")
        return [o["id"] for o in opts if counts[o["label"]] == 1]
    if t == "spelling":
        return [o["id"] for o in opts if o["label"] in puzzles.SPELLING_WORDS]
    if t == "notrule":
        entry = next(e for e in puzzles.NOT_RULES if p["instruction"].endswith("NOT " + e["rule"]))
        return [o["id"] for o in opts if o["label"] in entry["no"] and o["label"] not in entry["yes"]]
    if t == "rhyme":
        labels = [o["label"] for o in opts]
        entry = next(e for e in puzzles.ODD_RHYMES
                     if sum(l in e["rhymes"] for l in labels) == 3 and any(l in e["odd"] for l in labels)
                     and e["rhymes"][0] in labels)
        return [o["id"] for o in opts if o["label"] not in entry["rhymes"]]
    raise AssertionError("unknown type " + t)


def test_generators():
    print(f"[2] {GENERATIONS} generations of each puzzle type")
    rng = random.Random(1234)
    for name, gen in puzzles.GENERATORS.items():
        for i in range(GENERATIONS):
            p = gen(rng)
            ids = [o["id"] for o in p["options"]]
            expected = 16 if name == "emoji" else 4
            check(len(ids) == expected, f"{name}: {len(ids)} options")
            check(len(set(ids)) == len(ids), f"{name}: duplicate option ids")
            labels = [o["label"] for o in p["options"]]
            if name != "emoji":
                check(len(set(labels)) == len(labels), f"{name}: duplicate button labels {labels}")
            check(ids.count(p["answer"]) == 1, f"{name}: answer not exactly once in options")
            right = correct_options(p)
            check(right == [p["answer"]], f"{name}: expected exactly one correct ({p['answer']}), got {right} in {p}")
            # the public view must not leak the answer
            pub = puzzles.public_view(p, "x")
            check("answer" not in pub and "key" not in pub, f"{name}: public view leaks answer/key")

    # Ramp: rounds 1-2 only use the easy types.
    used = set()
    for _ in range(60):
        p = puzzles.make_puzzle(1, used, rng=rng)
        check(p["type"] in ("color", "arrow", "emoji"), f"round 1 got type {p['type']}")
    # No repeats within a game (until the pool is truly exhausted).
    used = set()
    seen = []
    for _ in range(100):
        seen.append(puzzles.make_puzzle(5, used, rng=rng)["key"])
    check(len(set(seen)) == len(seen), "a puzzle repeated within one game")


# ---------------------------------------------------------------------------
# 3. Unit tests: throw rules, Shuffle haunt, awards
# ---------------------------------------------------------------------------
def make_test_room(n_players):
    """A room with n connected players a, b, c, ... (no sockets needed)."""
    room = server.Room("TEST", "a")
    for token in "abcdefgh"[:n_players]:
        p = server.Player(token, token.upper())
        p.sid = "fake-sid-" + token          # counts as connected
        room.players[token] = p
    return room


def slow_targets(room, holder, trials=500):
    return {server.pick_slow_target(room, holder)[0].token for _ in range(trials)}


def test_throw_rules():
    print("[3] throw rules")
    # 3 alive, B just threw to A: a slow throw from A must never go back to B.
    room = make_test_room(3)
    room.holder, room.prev_thrower = "a", "b"
    picked = slow_targets(room, "a")
    check(picked == {"c"}, f"3 alive: slow throw went to {picked}, expected only c")

    # 4 alive: never back to B, but both others are possible.
    room = make_test_room(4)
    room.holder, room.prev_thrower = "a", "b"
    picked = slow_targets(room, "a")
    check(picked == {"c", "d"}, f"4 alive: slow throw went to {picked}, expected c and d")

    # Only 2 alive: the no-throw-back rule is off, it always goes to the other one.
    room = make_test_room(3)
    room.players["c"].lives = 0
    room.holder, room.prev_thrower = "a", "b"
    picked = slow_targets(room, "a")
    check(picked == {"b"}, f"2 alive: slow throw went to {picked}, expected b")

    # Round start: no previous thrower, nobody excluded.
    room = make_test_room(3)
    room.holder, room.prev_thrower = "a", None
    picked = slow_targets(room, "a")
    check(picked == {"b", "c"}, f"round start: slow throw went to {picked}, expected b and c")

    # Never to yourself, a ghost, or an offline player.
    room = make_test_room(4)
    room.players["c"].lives = 0
    room.players["d"].sid = None
    room.holder, room.prev_thrower = "a", None
    picked = slow_targets(room, "a")
    check(picked == {"b"}, f"slow throw went to {picked}, expected only b")


def test_shuffle_haunt():
    print("[3] Shuffle haunt never changes the answer")
    rng = random.Random(99)
    for name, gen in puzzles.GENERATORS.items():
        for _ in range(GENERATIONS):
            p = gen(rng)
            answer = p["answer"]
            ids_before = sorted(o["id"] for o in p["options"])
            labels_before = [o["label"] for o in p["options"]]
            answer_label = next(o["label"] for o in p["options"] if o["id"] == answer)
            puzzles.shuffle_options(p, rng)
            check(p["answer"] == answer, f"{name}: shuffle changed the answer id")
            check(sorted(o["id"] for o in p["options"]) == ids_before, f"{name}: shuffle changed the options")
            check([o["label"] for o in p["options"]] != labels_before, f"{name}: shuffle didn't move anything")
            check(next(o["label"] for o in p["options"] if o["id"] == answer) == answer_label,
                  f"{name}: shuffle changed what the answer button says")
            check(correct_options(p) == [answer], f"{name}: after shuffle the right answer changed")


def test_awards_unit():
    print("[3] awards: ties and skipped awards")
    room = make_test_room(3)
    room.stats = {t: server.new_stats() for t in "abc"}
    room.stats["a"].update(throws=5, fastest=0.81, best_streak=4, booms=2, throws_at={"b": 3, "c": 2})
    room.stats["b"].update(throws=5, fastest=0.809, best_streak=1, booms=2, throws_at={"a": 3})
    room.stats["c"].update(throws=1, fastest=1.5, best_streak=4, booms=1, throws_at={"a": 1})
    cards = {c["title"]: c for c in server.compute_awards(room)}
    check("Most Annoying Ghost" not in cards, "ghost award should be skipped when nobody haunted")
    check(cards["Fastest Hands"]["winners"] == ["A", "B"], "0.81 vs 0.809 should tie at 0.81s")
    check(cards["Fastest Hands"]["detail"] == "0.81s", "fastest detail should show the time")
    check(cards["Most Throws"]["winners"] == ["A", "B"], "tied throws should list both")
    check(cards["Biggest Betrayer"]["winners"] == ["A to B", "B to A"], "betrayer should list both pairs")
    check(cards["Unlucky"]["winners"] == ["A", "B"], "tied booms should list both")
    check(cards["Big Brain"]["winners"] == ["A", "C"], "tied streaks should list both")
    room.stats["c"]["haunts"] = 7
    cards = {c["title"]: c for c in server.compute_awards(room)}
    check(cards.get("Most Annoying Ghost", {}).get("winners") == ["C"], "ghost award missing")


# ---------------------------------------------------------------------------
# 4. Full games over real Socket.IO
# ---------------------------------------------------------------------------
def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Bot:
    """A fake phone. Records every message it receives."""

    def __init__(self, name, url):
        self.name = name
        self.url = url
        self.token = f"bot-{name}-{random.randrange(10**8):08d}"
        self.received = []           # (event, data) of EVERYTHING the server sent
        self.state = None
        self.acted_on = None         # avoid double-acting on the same state
        self.pending = None          # (puzzle_id, choice, correct_answer, send_at)
        self.next_haunt = 0.0
        self.client = None
        self.connect()

    def connect(self):
        self.client = sio_client.Client(reconnection=False)

        @self.client.on("*")
        def catch_all(event, data=None):
            self.received.append((event, data))
            if event == "state":
                self.state = data

        self.client.connect(self.url, transports=["websocket"])

    def emit(self, event, data=None):
        self.client.emit(event, data or {})

    def got(self, event):
        return [d for e, d in self.received if e == event]

    def wait_for(self, cond, timeout=5.0):
        end = time.time() + timeout
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.02)
        return False


def peek_answer(code):
    """The test cheats by reading the answer straight from the server."""
    with server.lock:
        room = server.rooms[code]
        return room.puzzle["answer"] if room.puzzle else None, room.puzzle_id


SLOW_DELAY = 0.45      # bots that "think" this long make a SLOW solve


def play_turn(bot, code):
    s = bot.state
    now = time.time()
    if not s or s["phase"] != "playing":
        bot.pending = None
        return

    me = next(p for p in s["players"] if p["token"] == bot.token)
    if me["lives"] <= 0:                                  # ghost: haunt whenever allowed
        if now >= bot.next_haunt:
            bot.next_haunt = now + server.HAUNT_COOLDOWN + 0.1
            bot.emit("haunt", {"kind": random.choice(server.HAUNTS)})
        return

    if s["holder"] != bot.token:
        bot.pending = None
        return

    # Load any Freeze / Hot Hands right away.
    for kind in s["powerups"]:
        if kind in server.LOADABLE and kind not in s["loaded"]:
            bot.emit("use_powerup", {"kind": kind})

    # A queued answer: send it when its "thinking time" is up.
    if bot.pending:
        pid, choice, correct, send_at = bot.pending
        # Haunts (like Shuffle) must never change the correct answer.
        answer_now, pid_now = peek_answer(code)
        if pid_now == pid and answer_now is not None:   # None = it just exploded
            check(answer_now == correct, "the correct answer changed while the puzzle was up")
        if now >= send_at:
            bot.pending = None
            bot.emit("answer", {"puzzle_id": pid, "choice": choice})
        return

    if s["frozen"]:
        return                                            # wait for the ice to melt
    marker = (s["puzzle"] or {}).get("id"), s["puzzle_state"], s["holder"]
    if marker == bot.acted_on:
        return
    if s["puzzle_state"] == "solving" and s["puzzle"]:
        answer, pid = peek_answer(code)
        if pid != s["puzzle"]["id"]:
            return
        bot.acted_on = marker
        wrong = [o["id"] for o in s["puzzle"]["options"] if o["id"] != answer]
        choice = random.choice(wrong) if random.random() < 0.12 else answer
        delay = SLOW_DELAY if random.random() < 0.4 else 0.0
        bot.pending = (pid, choice, answer, now + delay)
    elif s["puzzle_state"] == "armed":                    # fast solve: pick anyone
        bot.acted_on = marker
        targets = [p["token"] for p in s["players"]
                   if p["token"] != bot.token and p["lives"] > 0 and p["connected"]]
        if targets:
            bot.emit("throw", {"target": random.choice(targets)})


def walk(obj, path=""):
    """Yield (path, key, value) for every value inside nested dicts/lists."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield path, k, v
            yield from walk(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            yield path, i, v
            yield from walk(v, f"{path}[{i}]")


# The only places a number may appear in a message to a phone. Anything else
# numeric could be a sneaky time value.
NUMERIC_KEYS = {"round", "lives", "powerups", "streak", "solves_left", "cooldown", "scale"}
SUSPICIOUS_KEY_WORDS = ("fuse", "time", "remain", "deadline", "until", "second", "_at", "end")


def coverage(bots):
    """Which of the new features have shown up so far."""
    thrown = [d for b in bots for d in b.got("thrown")]
    return {
        "ghost haunted the holder": any(b.got("haunted") for b in bots),
        "ghost cooldown ring": any(b.got("haunt_ok") for b in bots),
        "fast throw": any(d["mode"] == "fast" for d in thrown),
        "slow throw": any(d["mode"] == "slow" for d in thrown),
        "power-up earned": any(b.got("powerup") for b in bots),
        "Reflect": any(d["reflected"] for d in thrown),
        "Freeze used": any("freeze" in d["effects"] for d in thrown),
        "Hot Hands used": any("hothands" in d["effects"] for d in thrown),
        "awards with ghost": any(
            d["phase"] == "gameover" and d["awards"]
            and any(a["title"] == "Most Annoying Ghost" for a in d["awards"])
            for b in bots for d in b.got("state")),
    }


def play_one_game(bots, code, do_reconnect):
    alice, cara = bots[0], bots[2]
    reconnected = not do_reconnect
    deadline = time.time() + 240
    while time.time() < deadline:
        if alice.state and alice.state["phase"] == "gameover":
            break
        # Mid-game reconnect: cara drops and comes back with the same token.
        if not reconnected and alice.state and alice.state["round"] >= 2:
            reconnected = True
            lives_before = next(p["lives"] for p in alice.state["players"] if p["token"] == cara.token)
            old = cara.received
            cara.client.disconnect()
            check(alice.wait_for(lambda: not next(p for p in alice.state["players"]
                                                  if p["token"] == cara.token)["connected"]),
                  "server should mark cara offline")
            cara.state = None
            cara.pending = None
            cara.acted_on = None
            cara.connect()
            cara.received = old + cara.received   # keep one log of everything cara got
            cara.emit("resume", {"token": cara.token, "code": code})
            check(cara.wait_for(lambda: cara.state is not None), "cara could not resume")
            me = next(p for p in cara.state["players"] if p["token"] == cara.token)
            check(me["lives"] <= lives_before and me["connected"], "cara lost her seat on reconnect")
            check(len(cara.state["players"]) == 3, "reconnect created a new seat")
        for bot in bots:
            play_turn(bot, code)
        time.sleep(0.02)

    for bot in bots:
        check(bot.wait_for(lambda b=bot: b.state and b.state["phase"] == "gameover"), f"{bot.name} never saw game over")
    final = alice.state
    living = [p for p in final["players"] if p["lives"] > 0]
    check(len(living) == 1 and final["winner"] == living[0]["token"], "exactly one winner expected")

    # Awards arrive with game over, for everyone.
    for bot in bots:
        awards = bot.state.get("awards")
        check(isinstance(awards, list) and awards, f"{bot.name} got no awards")
        for a in awards or []:
            check(a["icon"] and a["title"] and a["winners"] and a["detail"], f"incomplete award card {a}")
    titles = [a["title"] for a in final["awards"] or []]
    for needed in ("Fastest Hands", "Most Throws", "Biggest Betrayer", "Unlucky", "Big Brain"):
        check(needed in titles, f"missing award {needed}")
    check(next(a for a in final["awards"] if a["title"] == "Fastest Hands")["detail"].endswith("s"),
          "Fastest Hands should show a time")
    # Server-side: every explosion counted once; power-ups never over the limit.
    with server.lock:
        room = server.rooms[code]
        check(sum(s["booms"] for s in room.stats.values()) == final["round"], "booms don't add up")
        for p in room.players.values():
            check(len(p.powerups) <= server.MAX_POWERUPS, f"{p.name} holds too many power-ups")
        fuses = list(room.fuse_history)
    check(len(fuses) == final["round"], "one fuse per round")
    winner_name = next(p["name"] for p in final["players"] if p["token"] == final["winner"])
    print(f"    winner: {winner_name} after {final['round']} rounds; awards: {', '.join(titles)}")
    return fuses


def test_full_game():
    print("[4] full 3-player games over Socket.IO")
    # The real settings must be what the spec says...
    check((server.FUSE_MIN, server.FUSE_MAX) == (15.0, 35.0), "fuse range must be 15-35 s")
    check(server.HURRY_AT == 5.0 and server.WRONG_LOCKOUT == 1.5 and server.EXPLOSION_PAUSE == 3.0,
          "timing constants changed")
    check(server.STARTING_LIVES == 3, "players must start with 3 lives")
    check(server.FAST_SOLVE_SECONDS == 2.5, "FAST_SOLVE_SECONDS must be 2.5")
    check(server.HAUNT_COOLDOWN == 8.0 and server.FREEZE_SECONDS == 2.0, "ghost/freeze timing changed")
    check(server.STREAK_FOR_POWERUP == 3 and server.MAX_POWERUPS == 2, "power-up rules changed")
    # ...but shrink them so the test finishes quickly.
    server.FUSE_MIN, server.FUSE_MAX = 4.0, 6.0
    server.HURRY_AT = 1.0
    server.WRONG_LOCKOUT = 0.2
    server.EXPLOSION_PAUSE = 0.3
    server.FAST_SOLVE_SECONDS = 0.3       # bots answer instantly (fast) or after SLOW_DELAY (slow)
    server.HAUNT_COOLDOWN = 0.5
    server.FREEZE_SECONDS = 0.4
    # Hand out power-ups in a fixed order so each kind shows up early.
    order = iter(["reflect", "freeze", "hothands"] * 1000)
    server.random_powerup = lambda: next(order)

    port = free_port()
    threading.Thread(
        target=lambda: server.socketio.run(server.app, host="127.0.0.1", port=port,
                                           allow_unsafe_werkzeug=True, log_output=False),
        daemon=True,
    ).start()
    server.start_ticker()
    url = f"http://127.0.0.1:{port}"
    for _ in range(50):                       # wait for the server to come up
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)

    alice, bob, cara = Bot("alice", url), Bot("bob", url), Bot("cara", url)
    bots = [alice, bob, cara]

    # Bad join gives an error.
    alice.emit("join_room", {"token": alice.token, "name": "x", "code": "ZZZZ"})
    check(alice.wait_for(lambda: any(e == "error_msg" for e, _ in alice.received)), "bad code should error")

    alice.emit("create_room", {"token": alice.token, "name": "Alice"})
    check(alice.wait_for(lambda: alice.state is not None), "alice got no state after create")
    code = alice.state["code"]
    check(len(code) == 4 and all(c in server.CODE_LETTERS for c in code), f"bad code {code}")

    for bot in (bob, cara):
        bot.emit("join_room", {"token": bot.token, "name": bot.name.title(), "code": code.lower()})
    check(alice.wait_for(lambda: alice.state and len(alice.state["players"]) == 3), "3 players should be in lobby")

    # Only the host can start.
    bob.emit("start_game")
    time.sleep(0.2)
    check(alice.state["phase"] == "lobby", "non-host started the game")

    alice.emit("start_game")
    check(alice.wait_for(lambda: alice.state["phase"] == "playing"), "game did not start")

    # Late joiner is refused.
    dave = Bot("dave", url)
    dave.emit("join_room", {"token": dave.token, "name": "Dave", "code": code})
    check(dave.wait_for(lambda: any(e == "error_msg" for e, _ in dave.received)), "late join should be refused")
    dave.client.disconnect()

    # A living player can't haunt, and power-ups can't be used when not holding.
    living_non_holder = next(b for b in bots if b.token != alice.state["holder"])
    living_non_holder.emit("haunt", {"kind": "shake"})
    living_non_holder.emit("use_powerup", {"kind": "freeze"})
    time.sleep(0.2)
    check(not any(b.got("haunted") for b in bots), "a living player was able to haunt")

    # Play games until every new feature has been seen (each game is random).
    all_fuses = []
    for game in range(1, 7):
        all_fuses += play_one_game(bots, code, do_reconnect=(game == 1))
        # Power-ups and stats reset for the next game.
        if all(coverage(bots).values()):
            break
        alice.emit("play_again")
        check(alice.wait_for(lambda: alice.state["phase"] == "playing"), "play again did not start")
        check(all(not b.state["powerups"] for b in bots if b.state), "power-ups should clear on a new game")

    print(f"    played {game} game(s)")
    for feature, seen in coverage(bots).items():
        check(seen, f"never saw: {feature}")

    # ---- the important part: did the fuse leak? ----
    all_events = [(b.name, e, d) for b in bots for e, d in b.received]
    names = {e for _, e, _ in all_events}
    for needed in ("state", "explosion", "hurry", "thrown", "wrong", "round_start", "fast"):
        check(needed in names, f"never received a '{needed}' event")
    print(f"    {len(all_events)} messages received by the 3 bots, {len(all_fuses)} fuses to hide")

    for who, event, data in all_events:
        raw = json.dumps(data, ensure_ascii=False)
        for path, key, value in walk(data):
            if isinstance(key, str):
                k = key.lower()
                check(not any(w in k for w in SUSPICIOUS_KEY_WORDS),
                      f"suspicious key '{key}' in {event} to {who}")
            check(not isinstance(value, float), f"float {value} at {path}.{key} in {event} to {who}")
            if isinstance(value, int) and not isinstance(value, bool):
                # numbers only under known keys (list items: the key is the parent's name)
                owner = key if isinstance(key, str) else path.rsplit(".", 1)[-1]
                check(owner in NUMERIC_KEYS, f"number {value} at {path}.{key} in {event} to {who}")
        for f in all_fuses:
            for form in (repr(f), f"{f:.1f}", f"{f:.2f}", f"{f:.3f}"):
                check(form not in raw, f"fuse {form} appears in {event} to {who}: {raw[:200]}")

    # Opponents must never be sent the holder's puzzle.
    for b in bots:
        for e, d in b.received:
            if e == "state" and d.get("puzzle"):
                check(d["holder"] == b.token, f"{b.name} was sent someone else's puzzle")
                check("answer" not in d["puzzle"], "puzzle answer was sent to a phone")
            if e == "state" and d["holder"] != b.token:
                check(d["loaded"] == [] and d["solves_left"] == 0 and not d["frozen"],
                      f"{b.name} was sent the holder's private power-up state")

    # Haunts only ever reach the holder.
    for b in bots:
        check(all(d["ghost"] != b.token for d in b.got("haunted")), "a ghost haunted itself")

    for b in bots:
        b.client.disconnect()
    return code, url


# ---------------------------------------------------------------------------
# 6. Cyber Hack: content, generators, game rules, full games
# ---------------------------------------------------------------------------
import cyber_puzzles  # noqa: E402  (kept next to the tests that use it)
import cyberhack      # noqa: E402


def test_cyber_content():
    print("[6] Cyber Hack: hand-written lists")
    check(len(cyber_puzzles.SITES) >= 25, "need 25+ sites")
    check(len(cyber_puzzles.SAFE_FILES) >= 25, "need 25+ safe files")
    check(len(cyber_puzzles.WEAK_PASSWORDS) >= 25, "need 25+ weak passwords")
    check(len(cyber_puzzles.LOOKALIKES) >= 25, "need 25+ lookalike pairs")
    domains = [s["domain"] for s in cyber_puzzles.SITES]
    check(len(set(domains)) == len(domains), "duplicate site")
    for site in cyber_puzzles.SITES:
        check(len(site["real"]) >= 2, f"{site['name']} needs 2+ real addresses")
        for url in site["real"]:
            host = url.split("/")[0]
            check(host == site["domain"] or host.endswith("." + site["domain"]),
                  f"'{url}' is listed as real but isn't on {site['domain']}")
    names = [b for b, _ in cyber_puzzles.SAFE_FILES + cyber_puzzles.SCARY_SAFE_FILES]
    check(len(set(names)) == len(names), "duplicate file name")
    for _, ext in cyber_puzzles.SAFE_FILES + cyber_puzzles.SCARY_SAFE_FILES:
        check(ext in cyber_puzzles.SAFE_EXTENSIONS, f"'{ext}' isn't a safe extension")
    check(not cyber_puzzles.SAFE_EXTENSIONS & set(cyber_puzzles.DANGEROUS_EXTENSIONS), "an extension is both safe and dangerous")
    weak = [w for w, _ in cyber_puzzles.WEAK_PASSWORDS]
    check(len(set(weak)) == len(weak), "duplicate weak password")
    for w, why in cyber_puzzles.WEAK_PASSWORDS:
        check(len(w) <= 12 and why, f"weak password '{w}' should be short and have a reason")
    pairs = [(a, b) for a, b, *_ in cyber_puzzles.LOOKALIKES]
    check(len({tuple(sorted(p)) for p in pairs}) == len(pairs), "duplicate lookalike pair")
    for a, b, _, _, font in cyber_puzzles.LOOKALIKES:
        check(a != b and font in ("mono", "sans"), f"bad lookalike pair {a}/{b}")


def cyber_correct(p):
    """Independently work out which option ids are correct for a cyber puzzle."""
    opts = p["options"]
    t = p["type"]
    if t == "link":
        domain = p["meta"]["domain"]

        def real(url):
            host = url.split("/")[0]
            return host == domain or host.endswith("." + domain)
        want_real = "REALLY" in p["instruction"]
        return [o["id"] for o in opts if real(o["label"]) == want_real]
    if t == "file":
        def dangerous(name):
            return name.rsplit(".", 1)[1] in cyber_puzzles.DANGEROUS_EXTENSIONS
        want_danger = "DANGEROUS" in p["instruction"]
        return [o["id"] for o in opts if dangerous(o["label"]) == want_danger]
    if t == "password":
        weak = {w for w, _ in cyber_puzzles.WEAK_PASSWORDS}
        for o in opts:
            if o["label"] not in weak:
                check(len(o["label"]) >= 16, f"strong password '{o['label']}' is too short")
        want_weak = "WEAKEST" in p["instruction"]
        return [o["id"] for o in opts if (o["label"] in weak) == want_weak]
    if t == "chars":
        labels = [o["label"] for o in opts]
        counts = {l: labels.count(l) for l in labels}
        check(sorted(counts.values()) == [1, 15], f"chars grid not 15+1: {counts}")
        return [o["id"] for o in opts if counts[o["label"]] == 1]
    return correct_options(p)          # color + arrow: same as Hot Potato


def test_cyber_generators():
    print(f"[6] Cyber Hack: {GENERATIONS} generations of each puzzle type")
    rng = random.Random(4321)
    for name, gen in cyber_puzzles.GENERATORS.items():
        for _ in range(GENERATIONS):
            p = gen(rng)
            ids = [o["id"] for o in p["options"]]
            check(len(ids) == (16 if name == "chars" else 4), f"{name}: {len(ids)} options")
            check(len(set(ids)) == len(ids), f"{name}: duplicate option ids")
            if name != "chars":
                labels = [o["label"] for o in p["options"]]
                check(len(set(labels)) == len(labels), f"{name}: duplicate labels {labels}")
            right = cyber_correct(p)
            check(right == [p["answer"]], f"{name}: expected exactly one correct ({p['answer']}), got {right} in {p}")
            check(p["why"], f"{name}: no 'why' line")
            check(set(p["explain"]) <= set(ids) - {p["answer"]}, f"{name}: explanation for a wrong id")
            for oid in ids:
                if oid != p["answer"]:
                    check(cyber_puzzles.explain_wrong(p, oid), f"{name}: no explanation for {oid}")
            pub = cyber_puzzles.public_view(p, "x")
            for secret in ("answer", "key", "explain", "why", "meta"):
                check(secret not in pub, f"{name}: public view leaks '{secret}'")
    # No repeats for one player across a long game (150 puzzles ~ 7.5 minutes of fast answers).
    used = set()
    keys = [cyber_puzzles.make_puzzle(used, rng=rng)["key"] for _ in range(150)]
    check(len(set(keys)) == len(keys), "a cyber puzzle repeated within one game")


class CyberRig:
    """A CyberGame with no sockets: notify just records events."""

    def __init__(self, names="abc", seed=7):
        self.events = []
        self.now = 1000.0
        self.game = cyberhack.CyberGame([(n, n.upper()) for n in names],
                                        lambda ev, toks, data: self.events.append((ev, toks, data)),
                                        now=self.now, rng=random.Random(seed))

    def p(self, token):
        return self.game.players[token]

    def solve(self, token, right=True):
        pl = self.p(token)
        if pl.puzzle is None:                      # wait out a lockout
            self.now = max(self.now, pl.lock_until)
            self.game.tick(self.now)
        choice = pl.puzzle["answer"] if right else next(o["id"] for o in pl.puzzle["options"]
                                                        if o["id"] != pl.puzzle["answer"])
        self.game.answer(token, pl.puzzle_id, choice, now=self.now)

    def unlock(self, token, money):
        self.p(token).unlocked = True
        self.p(token).money = money


def test_cyber_rules():
    print("[6] Cyber Hack: game rules")
    C = cyberhack
    check(C.GAME_SECONDS == 450 and C.ATTACK_SOLVES == 3 and C.DEFEND_SOLVES == 2 and C.STEAL_PERCENT == 25,
          "Cyber Hack constants changed")

    # Bank ladder: 10, 15, 20, 25, 25...; a wrong answer resets the streak.
    rig = CyberRig()
    gains = []
    for _ in range(5):
        before = rig.p("a").money
        rig.solve("a")
        gains.append(rig.p("a").money - before)
    check(gains == [10, 15, 20, 25, 25], f"bank ladder wrong: {gains}")
    rig.solve("a", right=False)
    check(rig.p("a").puzzle is None and rig.p("a").streak == 0, "wrong answer should lock out and reset streak")
    rig.game.answer("a", rig.p("a").puzzle_id, "opt0", now=rig.now)   # locked: ignored
    before = rig.p("a").money
    rig.solve("a")
    check(rig.p("a").money - before == 10, "streak should restart at $10 after a wrong answer")
    check(any(ev == "cy_wrong" and d["why"] for ev, _, d in rig.events), "wrong answer should send a 'why'")

    # Unlock at $250 earned, and it stays unlocked after losing money.
    rig = CyberRig()
    while not rig.p("a").unlocked:
        rig.solve("a")
    check(rig.p("a").earned >= 250 and rig.p("a").earned - 25 < 250, "should unlock right when reaching $250")
    check(any(ev == "cy_unlocked" for ev, _, _ in rig.events), "no unlock event")
    rig.p("a").money = 0
    check(rig.p("a").unlocked, "unlock must be permanent")

    # Locked players can't be targeted (or hack).
    rig = CyberRig()
    rig.unlock("a", 100)
    rig.p("b").money = 500                       # rich but still locked
    check(rig.game.start_hack("a", "b", now=rig.now) is not None, "a locked player was targeted")
    check(rig.game.start_hack("b", "a", now=rig.now) is not None, "a locked player started a hack")
    rig.unlock("c", 0)
    check(rig.game.start_hack("a", "c", now=rig.now) is not None, "a $0 player was targeted")
    check(rig.game.start_hack("a", "a", now=rig.now) is not None, "a player hacked themself")

    # One hack at a time per player (either side).
    rig = CyberRig("abcd")
    for t in "abcd":
        rig.unlock(t, 100)
    check(rig.game.start_hack("a", "b", now=rig.now) is None, "valid hack refused")
    check(rig.p("a").kind == "attack" and rig.p("b").kind == "defend", "hack should switch puzzle kinds")
    check(any(ev == "cy_intrusion" and toks == ["b"] for ev, toks, _ in rig.events), "target got no intrusion alert")
    check(rig.game.start_hack("c", "b", now=rig.now) is not None, "busy target was hacked twice")
    check(rig.game.start_hack("a", "c", now=rig.now) is not None, "attacker started a second hack")
    check(rig.game.start_hack("b", "c", now=rig.now) is not None, "target started a hack while under attack")
    check(rig.game.start_hack("c", "a", now=rig.now) is not None, "attacker was hacked while busy")
    check(rig.game.start_hack("c", "d", now=rig.now) is None, "two separate hacks should be fine")

    # No bank money during a hack; wrong attack answers don't reset progress.
    money_b = rig.p("b").money
    rig.solve("a")
    rig.solve("a", right=False)
    check(rig.p("a").hack.attack_progress == 1, "a wrong attack answer reset progress")
    rig.solve("b")
    check(rig.p("b").money == money_b, "target earned bank money during a hack")

    # Attacker wins: steal 25% (floor), same-target cooldown 20 s.
    rig = CyberRig()
    rig.unlock("a", 0)
    rig.unlock("b", 200)
    rig.unlock("c", 300)                         # c is richest -> c has the bounty, not b
    rig.game.start_hack("a", "b", now=rig.now)
    for _ in range(3):
        rig.solve("a")
    check(rig.p("a").money == 50 and rig.p("b").money == 150, f"steal should be 25%: {rig.p('a').money}/{rig.p('b').money}")
    check(rig.p("a").hack is None and rig.p("a").kind == "bank", "hack should end and go back to the bank")
    rig.now += 5
    check(rig.game.start_hack("a", "b", now=rig.now) is not None, "same target allowed within 20 s")
    check(rig.game.start_hack("a", "c", now=rig.now) is None, "different target should be allowed")
    for _ in range(2):
        rig.solve("c")                           # c blocks it
    check(rig.p("a").traced == 1, "attacker should have been traced by c")
    rig.now += 16                                # 21 s after the first hack; the 10 s trace lockout is over too
    check(rig.game.start_hack("a", "b", now=rig.now) is None, "same target refused after 20 s")

    # Defender wins: attacker TRACED, pays $50 to the defender, 10 s hack lockout.
    rig = CyberRig()
    rig.unlock("a", 80)
    rig.unlock("b", 100)
    rig.game.start_hack("a", "b", now=rig.now)
    rig.solve("b")
    rig.solve("b")
    check(rig.p("a").money == 30 and rig.p("b").money == 150, "trace should move $50 attacker -> defender")
    rig.unlock("c", 100)
    check(rig.game.start_hack("a", "c", now=rig.now + 5) is not None, "traced attacker hacked within 10 s")
    check(rig.game.start_hack("a", "c", now=rig.now + 11) is None, "trace lockout should end after 10 s")

    # Money never goes negative: traced with only $20 -> $0, defender gets just $20.
    rig = CyberRig()
    rig.unlock("a", 20)
    rig.unlock("b", 100)
    rig.game.start_hack("a", "b", now=rig.now)
    rig.solve("b")
    rig.solve("b")
    check(rig.p("a").money == 0 and rig.p("b").money == 120, "trace took more money than the attacker had")
    # Steal from someone with $1 takes exactly $1.
    rig = CyberRig()
    rig.unlock("a", 0)
    rig.unlock("b", 1)
    rig.p("c").money = 5                         # locked richest player: no bounty this time
    rig.game.start_hack("a", "b", now=rig.now)
    for _ in range(3):
        rig.solve("a")
    check(rig.p("b").money == 0 and rig.p("a").money == 1, "steal from $1 should take $1")

    # Bounty: hacking the richest unlocked player pays +$50 from the bank.
    rig = CyberRig()
    rig.unlock("a", 0)
    rig.unlock("b", 400)
    rig.p("c").money = 100
    check(rig.game.bounty_tokens() == {"b"}, "richest unlocked player should have the bounty")
    rig.game.start_hack("a", "b", now=rig.now)
    for _ in range(3):
        rig.solve("a")
    check(rig.p("a").money == 100 + 50 and rig.p("b").money == 300, "bounty bonus missing")
    rig.p("c").money = 999                       # richest but locked -> nobody has it
    check(rig.game.bounty_tokens() == set(), "a locked richest player shouldn't have a bounty")

    # Final minute: double steal.
    rig = CyberRig()
    rig.unlock("a", 0)
    rig.unlock("b", 200)
    rig.unlock("c", 500)
    rig.now = rig.game.end_at - 30
    rig.game.tick(rig.now)
    check(rig.game.final_minute and any(ev == "cy_final_minute" for ev, _, _ in rig.events), "no final minute")
    rig.game.start_hack("a", "b", now=rig.now)
    for _ in range(3):
        rig.solve("a")
    check(rig.p("a").money == 100 and rig.p("b").money == 100, "final-minute steal should be 50%")

    # Time's up: everything freezes, results + awards.
    rig.now = rig.game.end_at + 0.1
    check(rig.game.tick(rig.now) and rig.game.over, "game should end at 0:00")
    rig.game.answer("c", "whatever", "opt0", now=rig.now)
    res = rig.game.results
    check([r["token"] for r in res["ranking"]] == ["c", "a", "b"], f"bad ranking {res['ranking']}")
    titles = [a["title"] for a in res["awards"]]
    check("Richest" in titles and "Master Thief" in titles and "Most Wanted" in titles, f"missing awards {titles}")
    check(rig.game.start_hack("a", "c", now=rig.now) is not None, "hack started after the game ended")

    # Awards: ties list every name.
    rig = CyberRig()
    for t in "abc":
        rig.p(t).money = 100
    cards = {c["title"]: c for c in rig.game.compute_awards()}
    check(cards["Richest"]["winners"] == ["A", "B", "C"], "tied richest should list all")
    check("Got Traced" not in cards, "awards nobody earned should be skipped")

    # Fuzz: thousands of random actions, money never negative.
    rng = random.Random(5)
    rig = CyberRig("abcd", seed=11)
    for _ in range(4000):
        token = rng.choice("abcd")
        roll = rng.random()
        if roll < 0.15:
            rig.unlock(token, rig.p(token).money)
            rig.game.start_hack(token, rng.choice("abcd"), now=rig.now)
        elif rig.p(token).puzzle:
            rig.solve(token, right=rng.random() < 0.8)
        rig.now += rng.random() * 0.5
        rig.game.tick(rig.now)
        if rig.game.over:
            break
        for pl in rig.game.players.values():
            check(pl.money >= 0, f"negative money: {pl.name} ${pl.money}")


def peek_cyber(code, token):
    with server.lock:
        p = server.rooms[code].cyber.players[token]
        return (p.puzzle["answer"] if p.puzzle else None), p.puzzle_id


def cyber_turn(bot, code, rng):
    s = bot.state
    now = time.time()
    if not s or s["phase"] != "hacking" or not s.get("cyber"):
        return
    c = s["cyber"]
    me = c["me"]
    for p in c["players"]:
        check(p["money"] >= 0, "negative money sent to a phone")

    # Start a hack now and then.
    if me["unlocked"] and not me["hack"] and not me["traced"] and now >= bot.next_hack:
        bot.next_hack = now + 0.4
        targets = [p["token"] for p in c["players"] if p["token"] != bot.token and p["unlocked"]
                   and not p["busy"] and p["money"] >= 1 and p["token"] not in me["cooldown"]]
        if targets:
            bot.attack_delay = rng.choice([0.03, 0.35])      # sometimes fast, sometimes slow
            bot.emit("cy_hack", {"target": rng.choice(targets)})
            return

    if not me["puzzle"]:
        return
    if bot.pending:
        pid, choice, send_at = bot.pending
        if now >= send_at:
            bot.pending = None
            bot.emit("cy_answer", {"puzzle_id": pid, "choice": choice})
        return
    if me["puzzle"]["id"] == bot.acted_on:
        return
    answer, pid = peek_cyber(code, bot.token)
    if pid != me["puzzle"]["id"]:
        return
    bot.acted_on = pid
    wrong = [o["id"] for o in me["puzzle"]["options"] if o["id"] != answer]
    choice = rng.choice(wrong) if rng.random() < 0.08 else answer
    delay = {"bank": 0.0, "attack": bot.attack_delay, "defend": 0.12}[me["kind"]]
    bot.pending = (pid, choice, now + delay)


def cyber_coverage(bots):
    results = [d for b in bots for d in b.got("cy_hack_result")]
    return {
        "unlocked": any(b.got("cy_unlocked") for b in bots),
        "intrusion alert": any(b.got("cy_intrusion") for b in bots),
        "successful hack": any(d["result"] == "stolen" for d in results),
        "traced hack": any(d["result"] == "traced" for d in results),
        "bounty bonus": any(d["bounty"] for d in results),
        "final-minute double": any(d["result"] == "stolen" and d["doubled"] for d in results),
        "wrong-answer why": any(d["why"] for b in bots for d in b.got("cy_wrong")),
        "results + awards": any(d["phase"] == "results" and d["cyber"]["results"]
                                and d["cyber"]["results"]["awards"] for b in bots for d in b.got("state")),
    }


def test_cyber_game(url):
    print("[6] Cyber Hack: full 3-player games over Socket.IO")
    cyberhack.GAME_SECONDS = 24          # test-only: short games
    cyberhack.FINAL_MINUTE = 9
    cyberhack.WRONG_LOCKOUT = 0.2
    cyberhack.TRACE_LOCKOUT = 1.0
    cyberhack.SAME_TARGET_COOLDOWN = 1.5
    rng = random.Random(2024)

    bots = [Bot(n, url) for n in ("quinn", "sam", "alex")]
    host = bots[0]
    for b in bots:
        b.pending, b.acted_on, b.next_hack, b.attack_delay = None, None, 0.0, 0.03
    host.emit("create_room", {"token": host.token, "name": "Quinn"})
    check(host.wait_for(lambda: host.state is not None), "no state after create")
    code = host.state["code"]
    check(host.state["mode"] == "hotpotato", "new rooms should default to Hot Potato")
    for b in bots[1:]:
        b.emit("join_room", {"token": b.token, "name": b.name.title(), "code": code})
    check(host.wait_for(lambda: len(host.state["players"]) == 3), "3 players should be in the lobby")

    bots[1].emit("set_mode", {"mode": "cyberhack"})              # not the host
    time.sleep(0.2)
    check(host.state["mode"] == "hotpotato", "non-host changed the mode")
    host.emit("set_mode", {"mode": "cyberhack"})
    check(all(b.wait_for(lambda b=b: b.state["mode"] == "cyberhack") for b in bots), "mode change didn't reach everyone")

    games = 0
    for games in range(1, 6):
        host.emit("start_game")
        check(host.wait_for(lambda: host.state["phase"] == "hacking"), "cyber game didn't start")
        check(host.state["cyber"]["ms_left"] <= cyberhack.GAME_SECONDS * 1000, "timer too long")
        for b in bots:
            b.pending, b.acted_on = None, None
        deadline = time.time() + cyberhack.GAME_SECONDS + 15
        while time.time() < deadline and host.state["phase"] != "results":
            for b in bots:
                cyber_turn(b, code, rng)
            time.sleep(0.01)
        for b in bots:
            check(b.wait_for(lambda b=b: b.state["phase"] == "results"), f"{b.name} never saw results")
        res = host.state["cyber"]["results"]
        ranking = [r["money"] for r in res["ranking"]]
        check(ranking == sorted(ranking, reverse=True), "ranking not sorted by money")
        titles = [a["title"] for a in res["awards"]]
        check("Richest" in titles and "Bank Grinder" in titles, f"missing awards: {titles}")
        print(f"    game {games}: {', '.join(f'{r['name']} ${r['money']}' for r in res['ranking'])}; awards: {', '.join(titles)}")
        if all(cyber_coverage(bots).values()):
            break

    for feature, seen in cyber_coverage(bots).items():
        check(seen, f"Cyber Hack never saw: {feature}")
    print(f"    played {games} Cyber Hack game(s)")

    # No answers or explanations ever reach a phone.
    for b in bots:
        for e, d in b.received:
            if e == "state" and d.get("cyber") and d["cyber"]["me"] and d["cyber"]["me"]["puzzle"]:
                for secret in ("answer", "explain", "why", "meta", "key"):
                    check(secret not in d["cyber"]["me"]["puzzle"], f"cyber puzzle leaked '{secret}'")

    # The host can switch back, and Hot Potato still starts normally afterwards.
    host.emit("set_mode", {"mode": "hotpotato"})
    check(host.wait_for(lambda: host.state["mode"] == "hotpotato"), "couldn't switch back to Hot Potato")
    check(host.state["phase"] == "results" and host.state.get("cyber") and host.state["cyber"]["results"],
          "switching mode on the results screen lost the results")
    host.emit("play_again")
    check(host.wait_for(lambda: host.state["phase"] == "playing"), "Hot Potato didn't start after Cyber Hack")
    check("cyber" not in host.state, "Hot Potato state still carries Cyber Hack data")
    check(host.state["holder"] in [b.token for b in bots], "Hot Potato has no bomb holder")
    for b in bots:
        b.client.disconnect()


# ---------------------------------------------------------------------------
# 5. Room codes + idle cleanup
# ---------------------------------------------------------------------------
def test_codes_and_cleanup(code):
    print("[5] room codes and idle cleanup")
    for _ in range(500):
        c = server.new_room_code()
        check(not set(c) & set("OI01L"), f"confusing letter in code {c}")
    with server.lock:
        server.rooms[code].last_activity -= 31 * 60
    time.sleep(0.5)
    with server.lock:
        check(code not in server.rooms, "idle room was not deleted")


if __name__ == "__main__":
    test_content_lists()
    test_generators()
    test_throw_rules()
    test_shuffle_haunt()
    test_awards_unit()
    test_cyber_content()
    test_cyber_generators()
    test_cyber_rules()
    game_code, server_url = test_full_game()
    test_cyber_game(server_url)
    test_codes_and_cleanup(game_code)
    print()
    if failures:
        print(f"FAILED: {len(failures)} problem(s)")
        raise SystemExit(1)
    print("ALL TESTS PASSED")
