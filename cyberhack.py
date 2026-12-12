"""
Cyber Hack: the second game mode.

Everyone hacks the bank at the same time, solving puzzles for money. Once a
player has earned $250 from the bank they unlock PLAYER HACKING and can
race another unlocked player to steal 25% of their money. Most money when
the 7:30 timer runs out wins.

How it fits into app.py
-----------------------
This file knows nothing about Flask or Socket.IO. app.py creates one
`CyberGame` per room when the host starts a Cyber Hack game, then:
  * calls game.answer(...), game.start_hack(...) when phones send taps,
  * calls game.tick(now) from the background ticker,
  * calls game.state_for(token, ...) to build what each phone sees.
The game reports things that should pop up on phones ("you got +$15",
"INTRUSION DETECTED", ...) through the `notify(event, tokens, data)`
function app.py gives it. That also makes the game easy to unit-test: the
test passes in a notify that just records events.

The server owns ALL money. Phones only send "answer X" and "hack player Y".
"""

import random
import time

import cyber_puzzles

# ---------------------------------------------------------------------------
# Rules (the test shrinks the timers so a whole game is quick)
# ---------------------------------------------------------------------------
GAME_SECONDS = 450              # 7:30
FINAL_MINUTE = 60               # last 60 s: "FINAL MINUTE", steals doubled

BANK_BASE = 10                  # first correct bank answer: +$10
BANK_STREAK_STEP = 5            # +$5 more for each answer in a row...
BANK_MAX = 25                   # ...up to +$25
WRONG_LOCKOUT = 2.0             # seconds frozen after a wrong answer ("ALARM")

UNLOCK_AT = 250                 # lifetime bank earnings to unlock player hacking
ATTACK_SOLVES = 3               # attacker must solve this many to steal
DEFEND_SOLVES = 2               # target must solve this many to block
STEAL_PERCENT = 25              # of the target's money (x2 in the final minute)
TRACE_PENALTY = 50              # traced attacker pays the defender up to this much
TRACE_LOCKOUT = 10.0            # traced attacker can't hack for this long
SAME_TARGET_COOLDOWN = 20.0     # can't hack the same person again for this long
BOUNTY_BONUS = 50               # extra from the bank for hacking the richest player

FEED_LENGTH = 8                 # how many ticker lines phones get


class CyberPlayer:
    def __init__(self, token, name):
        self.token = token
        self.name = name
        self.money = 0
        self.earned = 0             # lifetime bank earnings (never goes down)
        self.unlocked = False       # player hacking unlocked (permanent)
        self.streak = 0             # bank answers in a row

        # current puzzle
        self.kind = "bank"          # bank | attack | defend
        self.puzzle = None          # full puzzle dict (with answer!) or None while locked out
        self.puzzle_id = None
        self.last_type = None
        self.used_keys = set()      # this player's puzzles so far (no repeats)
        self.lock_until = 0.0       # wrong-answer lockout

        # hacking
        self.hack = None            # the Hack this player is in (either side)
        self.trace_until = 0.0      # traced: can't start a hack before this
        self.cooldowns = {}         # target token -> time we may hack them again

        # numbers for the awards
        self.stolen = 0             # total stolen from others
        self.blocked = 0            # hacks they blocked
        self.times_hacked = 0       # successful hacks against them
        self.traced = 0             # their hacks that failed


class Hack:
    """One live race: attacker solving ATTACK_SOLVES vs target solving DEFEND_SOLVES."""

    def __init__(self, attacker, target):
        self.attacker = attacker
        self.target = target
        self.attack_progress = 0
        self.defend_progress = 0


class CyberGame:
    def __init__(self, players, notify, now=None, rng=None):
        """players: list of (token, name). notify(event, tokens, data): see top."""
        now = time.monotonic() if now is None else now
        self.notify = notify
        self.rng = rng or random.Random()
        self.players = {t: CyberPlayer(t, n) for t, n in players}
        self.end_at = now + GAME_SECONDS
        self.final_minute = False
        self.over = False
        self.feed = []
        self.results = None
        self.last_sync = now
        for p in self.players.values():
            self.give_puzzle(p)

    # ------------------------------------------------------------------ helpers
    def log(self, line):
        """Add a line to the ticker feed at the bottom of every screen."""
        self.feed.append(line)
        self.feed = self.feed[-FEED_LENGTH:]

    def give_puzzle(self, p):
        p.puzzle = cyber_puzzles.make_puzzle(p.used_keys, p.last_type, self.rng)
        p.last_type = p.puzzle["type"]
        p.puzzle_id = "%08x" % self.rng.getrandbits(32)

    def set_kind(self, p, kind, now):
        """Switch a player to bank / attack / defend puzzles (new puzzle now,
        or when their lockout ends)."""
        p.kind = kind
        if now >= p.lock_until:
            self.give_puzzle(p)

    def bounty_tokens(self):
        """The richest player has a bounty, if they've unlocked hacking.
        Ties: every tied richest unlocked player has one."""
        top = max((p.money for p in self.players.values()), default=0)
        if top <= 0:
            return set()
        return {p.token for p in self.players.values() if p.money == top and p.unlocked}

    def can_hack(self, attacker, target, now):
        """None if attacker may start hacking target right now, else the reason."""
        if self.over:
            return "The game is over."
        if not attacker.unlocked:
            return f"Earn ${UNLOCK_AT} from the bank to unlock player hacking."
        if target is attacker:
            return "You can't hack yourself."
        if not target.unlocked:
            return f"{target.name} is still 🔒 locked."
        if attacker.hack:
            return "You're already in a hack."
        if target.hack:
            return f"{target.name} is busy."
        if now < attacker.trace_until:
            return "You were TRACED. Lie low for a few seconds."
        if now < attacker.cooldowns.get(target.token, 0):
            return f"Too soon to hack {target.name} again."
        if target.money < 1:
            return f"{target.name} has no money."
        return None

    # --------------------------------------------------------------- phone taps
    def answer(self, token, puzzle_id, choice, now=None):
        now = time.monotonic() if now is None else now
        p = self.players.get(token)
        if self.over or not p or not p.puzzle or puzzle_id != p.puzzle_id or now < p.lock_until:
            return                                      # stale or locked out
        puzzle = p.puzzle

        if choice != puzzle["answer"]:
            # ALARM: 2 s lockout and a one-line explanation. Attack/defend
            # progress is NOT reset, but the bank streak is.
            p.streak = 0
            p.lock_until = now + WRONG_LOCKOUT
            p.puzzle = None                             # new one when the lockout ends
            self.notify("cy_wrong", [p.token], {"why": cyber_puzzles.explain_wrong(puzzle, choice)})
            return

        if p.kind == "bank":
            p.streak += 1
            gain = min(BANK_BASE + BANK_STREAK_STEP * (p.streak - 1), BANK_MAX)
            p.money += gain
            p.earned += gain
            self.notify("cy_gain", [p.token], {"amount": gain})
            if not p.unlocked and p.earned >= UNLOCK_AT:
                p.unlocked = True
                self.log(f"🔓 {p.name} unlocked player hacking")
                self.notify("cy_unlocked", [p.token], {})
            self.give_puzzle(p)
        elif p.kind == "attack":
            p.hack.attack_progress += 1
            if p.hack.attack_progress >= ATTACK_SOLVES:
                self.finish_hack(p.hack, attacker_won=True, now=now)
            else:
                self.give_puzzle(p)
        else:  # defend
            p.hack.defend_progress += 1
            if p.hack.defend_progress >= DEFEND_SOLVES:
                self.finish_hack(p.hack, attacker_won=False, now=now)
            else:
                self.give_puzzle(p)

    def start_hack(self, attacker_token, target_token, now=None):
        """Returns None on success, or a message explaining why not."""
        now = time.monotonic() if now is None else now
        attacker = self.players.get(attacker_token)
        target = self.players.get(target_token)
        if not attacker or not target:
            return "No such player."
        problem = self.can_hack(attacker, target, now)
        if problem:
            return problem
        hack = Hack(attacker, target)
        attacker.hack = target.hack = hack
        # During a hack neither side earns bank money: their puzzles become
        # hack / firewall puzzles right away.
        self.set_kind(attacker, "attack", now)
        self.set_kind(target, "defend", now)
        self.log(f"💻 {attacker.name} is hacking {target.name}…")
        self.notify("cy_intrusion", [target.token], {"attacker": attacker.token, "name": attacker.name})
        return None

    def finish_hack(self, hack, attacker_won, now):
        a, t = hack.attacker, hack.target
        result = {"attacker": a.token, "target": t.token,
                  "attacker_name": a.name, "target_name": t.name}
        if attacker_won:
            bounty = t.token in self.bounty_tokens()
            percent = STEAL_PERCENT * (2 if self.final_minute else 1)
            amount = min(t.money, max(1, t.money * percent // 100))
            t.money -= amount
            a.money += amount
            a.stolen += amount
            t.times_hacked += 1
            if bounty:
                a.money += BOUNTY_BONUS                 # paid by the bank, not the target
            line = f"💸 {a.name} stole ${amount} from {t.name}"
            if bounty:
                line += f" (+${BOUNTY_BONUS} BOUNTY)"
            self.log(line)
            result.update(result="stolen", amount=amount, bounty=bounty, doubled=self.final_minute)
        else:
            penalty = min(TRACE_PENALTY, a.money)       # never below $0
            a.money -= penalty
            t.money += penalty
            a.traced += 1
            t.blocked += 1
            a.trace_until = now + TRACE_LOCKOUT
            self.log(f"🚨 {a.name} got TRACED by {t.name}")
            result.update(result="traced", amount=penalty, bounty=False, doubled=False)

        a.cooldowns[t.token] = now + SAME_TARGET_COOLDOWN
        a.hack = t.hack = None
        self.set_kind(a, "bank", now)
        self.set_kind(t, "bank", now)
        self.notify("cy_hack_result", [a.token, t.token], result)

    # --------------------------------------------------------------- the clock
    def tick(self, now=None):
        """Called 10x/second. Returns True when phones need a fresh state."""
        now = time.monotonic() if now is None else now
        if self.over:
            return False
        changed = False
        if now >= self.end_at:
            self.end(now)
            return True
        if not self.final_minute and self.end_at - now <= FINAL_MINUTE:
            self.final_minute = True
            self.log("⏰ FINAL MINUTE: steals are doubled!")
            self.notify("cy_final_minute", None, {})
            changed = True
        for p in self.players.values():
            if p.puzzle is None and now >= p.lock_until:
                self.give_puzzle(p)                     # lockout over
                changed = True
        # Once a second anyway, so the timer and cooldowns stay in sync.
        if now - self.last_sync >= 1.0:
            self.last_sync = now
            changed = True
        return changed

    def end(self, now):
        """Time's up: freeze everything and work out the results."""
        self.over = True
        for p in self.players.values():
            p.hack = None
            p.puzzle = None
        ranking = sorted(self.players.values(), key=lambda p: -p.money)
        self.results = {
            "ranking": [{"token": p.token, "name": p.name, "money": p.money} for p in ranking],
            "awards": self.compute_awards(),
        }
        self.notify("cy_game_over", None, {})

    def compute_awards(self):
        """Award cards. Ties list every tied name; awards nobody earned are skipped."""
        cards = []

        def add(icon, title, attr, detail):
            values = {p: getattr(p, attr) for p in self.players.values()}
            top = max(values.values(), default=0)
            if top <= 0:
                return
            cards.append({"icon": icon, "title": title,
                          "winners": [p.name for p, v in values.items() if v == top],
                          "detail": detail(top)})

        def times(n):
            return f"{n} time{'' if n == 1 else 's'}"

        add("💰", "Richest", "money", lambda n: f"${n}")
        add("🕵️", "Master Thief", "stolen", lambda n: f"${n} stolen")
        add("🛡️", "Firewall", "blocked", lambda n: f"{n} hack{'' if n == 1 else 's'} blocked")
        add("🚨", "Most Wanted", "times_hacked", lambda n: f"hacked {times(n)}")
        add("🏦", "Bank Grinder", "earned", lambda n: f"${n} from the bank")
        add("🤡", "Got Traced", "traced", lambda n: f"traced {times(n)}")
        return cards

    # ------------------------------------------------------------ what phones see
    def state_for(self, token, connected, now=None):
        """The `cyber` part of one phone's state. `connected`: token -> bool."""
        now = time.monotonic() if now is None else now
        me = self.players.get(token)
        bounty = self.bounty_tokens()
        data = {
            "ms_left": max(0, int((self.end_at - now) * 1000)) if not self.over else 0,
            "final_minute": self.final_minute,
            "over": self.over,
            "unlock_at": UNLOCK_AT,
            "attack_needed": ATTACK_SOLVES,
            "defend_needed": DEFEND_SOLVES,
            "feed": list(self.feed),
            "players": [
                {"token": p.token, "name": p.name, "money": p.money, "unlocked": p.unlocked,
                 "bounty": p.token in bounty, "busy": p.hack is not None,
                 "under_attack": p.hack is not None and p.hack.target is p,
                 "connected": connected.get(p.token, False)}
                for p in sorted(self.players.values(), key=lambda p: -p.money)
            ],
            "results": self.results,
            "me": None,
        }
        if me:
            hack = None
            if me.hack:
                hack = {"role": "attacker" if me.hack.attacker is me else "target",
                        "attacker": me.hack.attacker.token, "target": me.hack.target.token,
                        "attack_progress": me.hack.attack_progress,
                        "defend_progress": me.hack.defend_progress}
            data["me"] = {
                "money": me.money,
                "earned": me.earned,
                "unlocked": me.unlocked,
                "streak": me.streak,
                "kind": me.kind,
                "locked": now < me.lock_until,
                "traced": now < me.trace_until,
                "cooldown": [t for t, until in me.cooldowns.items() if now < until],
                "hack": hack,
                "puzzle": (cyber_puzzles.public_view(me.puzzle, me.puzzle_id)
                           if me.puzzle and not self.over else None),
            }
        return data
