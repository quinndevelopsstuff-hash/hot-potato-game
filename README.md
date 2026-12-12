# 💣 Hot Potato

A party game for phones. Everyone opens the same web page on their own
phone and joins a room with a 4-letter code. The host picks one of two
modes in the lobby (and can switch on the game-over screen):

* **💣 Hot Potato**: pass a ticking bomb around. Nobody knows when it will
  blow up.
* **💻 Cyber Hack**: everyone hacks a bank at the same time for money, then
  starts hacking each other. Most money after 7:30 wins.

2–8 players per room, best with 3.

## 💣 Hot Potato

* The bomb holder gets a quick puzzle. Solve it, then tap a friend's name to
  throw them the bomb. Get it wrong and you're locked out for 1.5 s, then
  you get a new puzzle.
* The fuse is a secret 15–35 seconds. It speeds up its ticking in the last
  few seconds. Whoever is holding the bomb when it goes off loses a life.
* Everyone starts with 3 lives. Last player standing wins.

The puzzles take 2–4 seconds and each has a trap: the answer that jumps out
at you is wrong. Tap the INK color of the word "RED" printed in blue. Find
the biggest thing in real life when "ANT" is drawn huge. Spot the 😑 in a
sea of 😐. Rounds 1–2 only use the quick visual puzzles; word puzzles join
from round 3.

### Fast and slow throws

The server times how long you take to get the right answer.

* **⚡ Fast** (2.5 s or less): you choose who gets the bomb, even the
  person who just threw it to you.
* **🎲 Slow**: no choice. Fate throws it to a random living player, but never
  back to whoever threw it to you. Everyone else watches a short spinner land
  on the unlucky one. With only 2 players left, it simply goes to the other
  player. At the start of a round nobody threw it yet, so nobody is excluded.

### Power-ups

Get 3 answers right in a row (across turns) to earn a random power-up. You
can hold 2; they sit at the bottom of your screen. A wrong answer or
exploding resets your streak. Power-ups carry over between rounds but are
cleared when a new game starts.

* **🪞 Reflect**: automatic. The next time someone throws the bomb at you, it
  bounces straight back to them. Both of you see "REFLECTED!". A reflected
  bomb can't be reflected again, so there's no endless ping-pong. Anything
  the thrower loaded (Freeze, Hot Hands) bounces back with it.
* **🧊 Freeze**: tap it while holding the bomb to load it. Whoever catches
  your next throw can't answer for 2 seconds (their puzzle is iced over).
* **🔥 Hot Hands**: tap it to load it. Whoever catches your next throw has to
  solve 2 puzzles in a row before they can throw.

Load them while you're solving or right after: they go with your next
throw, fast or slow.

### 👻 Ghosts

Out of lives? You're not out of the game. You become a ghost: you still see
who has the bomb and hear the ticking, and you get 3 haunt buttons that hit
whoever is holding the bomb:

* **Shake**: their screen shakes for 1.5 s.
* **Shuffle**: their answer buttons jump to new positions.
* **Fake Boom**: a 0.6 s fake explosion on their screen.

After each haunt all 3 buttons recharge for 8 seconds (the ring shows the
cooldown). The holder sees a small 👻 badge with your name. Haunts can never
change which answer is right: Shuffle only moves the buttons.

### Awards

At the end of a game, award cards pop up one by one before the Play Again
button: ⚡ Fastest Hands (with the time), 🎯 Most Throws, 🗡️ Biggest Betrayer
(most throws at one person), 💀 Unlucky (most explosions), 👻 Most Annoying
Ghost (most haunts; skipped if nobody haunted) and 🧠 Big Brain (longest
streak). Ties show every tied name.

## 💻 Cyber Hack

A 7:30 race for money, shown on a big timer at the top of every screen.
Green-on-black terminal look, scanlines, beeps and key clicks.

### Hacking the bank

You always have a bank puzzle in front of you. A right answer pays **+$10**,
then $5 more for each answer in a row, up to **+$25** per answer. A wrong
answer sets off the **ALARM**: a red flash, a 2-second lockout, your streak
resets, and a one-line explanation of the trick appears (for example
*"paypa1 uses the number 1, not a lowercase L"*), so you learn it.

### Hacking players

Once you've earned **$250 from the bank** in total, player hacking unlocks
for good (🔓), even if you lose money later. Only unlocked players can hack,
and only unlocked players can be hacked; locked players have a 🔒.

Tap **Hack a player** and pick an unlocked player with money. It's a live
race:

* You (the attacker) must solve **3** hack puzzles. A wrong answer costs the
  2 s lockout but keeps your progress.
* Their phone flashes **⚠️ INTRUSION DETECTED** with an alarm, shows your
  progress, and turns their bank puzzles into firewall puzzles. Solving
  **2** blocks you.
* **You finish first**: you steal **25%** of their money.
* **They finish first**: you're **TRACED**. You pay them $50 (or whatever
  you have, never below $0) and can't hack anyone for 10 seconds.

Nobody earns bank money during a hack. Each player can only be in one hack
at a time (busy players show "busy"), and you can't hack the same person
again for 20 seconds.

### Bounty, final minute, results

* The richest player (if they're unlocked) wears a glowing **💰 BOUNTY**
  tag. Successfully hacking them pays an extra **$50** from the bank.
* At **1:00** left: "FINAL MINUTE", a faster beat, and every successful
  steal is doubled (50%).
* At **0:00** everything freezes. The results show the final ranking, then
  award cards: 💰 Richest, 🕵️ Master Thief (most stolen), 🛡️ Firewall (most
  hacks blocked), 🚨 Most Wanted (hacked the most), 🏦 Bank Grinder (most
  from the bank) and 🤡 Got Traced (most failed hacks). Ties show every name.

The scoreboard (money, 🔒/🔓, bounty, "under attack") is always on screen,
with a ticker of what's happening at the bottom ("Quinn stole $84 from
Alex", "Sam got TRACED by Alex").

### Cyber puzzles

Same rules as Hot Potato's puzzles (2–4 seconds, one trap, tap only, exactly
one right answer), with a hacker theme:

* **Real link**: "Which link is REALLY PayPal?" (paypal.com vs paypa1.com vs
  paypal.com.verify-login.net...) or "Which PayPal link is FAKE?"
* **Malware file**: "Which file is DANGEROUS?" (invoice.pdf.exe hiding among
  harmless files, some with scary names) or "Which file is SAFE to open?"
* **Passwords**: tap the WEAKEST (P@ssw0rd among long random ones) or the
  STRONGEST.
* **Lookalike characters**: find the 0 in a grid of O's, the rn among m's.
* **Terminal color and arrow traps**: Hot Potato's traps, in green.

## How it's built

| File | What it does |
|---|---|
| `app.py` | Flask + Flask-SocketIO server: rooms, lobby, reconnects, game modes, and all of Hot Potato (game loop, timers, throw rules, power-ups, ghosts, awards) |
| `puzzles.py` | Hot Potato puzzle generators and every hand-written word list |
| `cyberhack.py` | Cyber Hack: money, bank, player hacks, bounty, timer, results. No Flask code, so it's easy to read and test |
| `cyber_puzzles.py` | Cyber Hack puzzle generators and their hand-written lists |
| `static/index.html` | The single page (landing, lobby, game screens) |
| `static/game.js` | Phone client: landing, lobby, mode picker, Hot Potato screens, sounds, vibration, wake lock |
| `static/cyber.js` | Phone client for Cyber Hack: terminal screens, hack race, money animations, beeps |
| `static/style.css` | Dark theme, huge buttons, the pulsing "you have the bomb" background, and the green terminal theme |
| `static/socket.io.min.js` | The Socket.IO browser library (v4), copied in so there's no CDN or build step |
| `test_game.py` | Tests for both modes: puzzle checks, rule unit tests, full 3-bot games |
| `setup.sh` / `update.sh` | Install and update on the Pi |

There's no database: all state is in memory. Restarting the server ends every
game. The server makes every puzzle, checks every answer, times every solve,
and owns all money, power-ups and stats. Phones never learn the answer or
the fuse length; they only send what was tapped ("answer X", "throw to Y",
"use Freeze", "haunt: Shake", "hack player Z").

### Tuning the rules

All the numbers are constants at the top of `app.py` (Hot Potato) and
`cyberhack.py` (Cyber Hack), for example:

```python
# app.py
FAST_SOLVE_SECONDS = 2.5    # solve faster than this = you choose the target
STREAK_FOR_POWERUP = 3      # correct answers in a row to earn a power-up
HAUNT_COOLDOWN = 8.0

# cyberhack.py
GAME_SECONDS = 450          # 7:30
UNLOCK_AT = 250             # bank earnings to unlock player hacking
ATTACK_SOLVES = 3
DEFEND_SOLVES = 2
STEAL_PERCENT = 25
```

Change one, then `./update.sh` (or restart the service). The test script
checks the main ones still match the original rules, so if you change one
on purpose, update the matching check in `test_game.py` too (search for the
constant's name).

## Install on the Pi

```bash
git clone https://github.com/quinndevelopsstuff-hash/hot-potato-game.git
```

```bash
cd hot-potato-game
```

```bash
sudo ./setup.sh
```

`setup.sh` installs `python3-venv` if it's missing, creates `.venv`,
installs the requirements, writes and starts the `hotpotato` systemd service
(it runs as your user, not root), and runs

```
tailscale funnel --bg --https=10000 http://127.0.0.1:5077
```

That command only **adds** a funnel on port 10000. It doesn't reset or touch
anything you already serve on 443 or 8443. When it's done, the script prints
the URL to open on your phones, something like
`https://fivepi.your-tailnet.ts.net:10000`.

You can run `setup.sh` again any time; it's safe to repeat.

If Funnel fails, it's usually because Funnel isn't allowed for this machine
in your tailnet policy (Tailscale admin console → Access controls, the
`funnel` node attribute). The game still runs locally either way.

Watch the logs:

```bash
journalctl -u hotpotato -f
```

## Update

```bash
./update.sh
```

This does `git pull`, `pip install -r requirements.txt`, and restarts the
service. It asks for your sudo password for the restart. If an update changes
`setup.sh` itself, run `sudo ./setup.sh` instead.

Phones fetch fresh files on every load, so after an update everyone just
refreshes. They keep their seat.

## Change the port

The game listens on `127.0.0.1:5077`. To change it, edit the top of
`setup.sh`:

```bash
PORT=5077            # local port the game listens on
FUNNEL_PORT=10000    # public HTTPS port (Funnel allows only 443, 8443, 10000)
```

then run `sudo ./setup.sh` again. The script passes `PORT` to the app through
the `HOTPOTATO_PORT` environment variable in the systemd unit and points the
funnel at it.

If you change the port after a funnel is already set up, remove the old
funnel first, or it will keep pointing at the old port:

```bash
sudo tailscale funnel --https=10000 off
```

When running by hand, `HOTPOTATO_PORT=6000 python app.py` works too.

## Add puzzle content

Everything lives in `puzzles.py`, in lists named in CAPITALS:

| List | Puzzle | Shape of an entry |
|---|---|---|
| `REAL_SIZES` | Size trap | `"WHALE": 25,` (name → real size in meters, a rough number is fine) |
| `EMOJI_PAIRS` | Spot the impostor | `("😀", "😃"),` two emoji that differ on close inspection |
| `SPELLING_WORDS` | Spelled right | `"rhythm": ["rythm", "rhythym", "rhytm"],` (right → 3 wrong) |
| `NOT_RULES` | Not-the-rule | `{"rule": "a bird", "yes": [...3 or more...], "no": [...1 or more...]}` |
| `ODD_RHYMES` | Odd rhyme | `{"rhymes": ["dough", "though", "sew"], "odd": ["cough"]}` |

Rules that keep every puzzle to exactly one correct answer:

* **Spelling:** a wrong spelling must not be accepted anywhere. That rules
  out British spellings (judgement, licence) and real words (calender,
  peace).
* **Not-the-rule:** every `yes` item must clearly belong and every `no` item
  must clearly not belong. The puzzle shows 3 `yes` + 1 `no`. Skip anything
  people argue about (tomato, Pluto, peanut).
* **Odd rhyme:** use American English. The first word in `rhymes` is always
  shown, so make it the one the odd word is spelled like. Skip words with
  two pronunciations (read, lead, tear, wind, bow, live).
* **Size:** two items are only shown together when one is at least 4× bigger
  than the other, so close calls never come up.
* **Emoji:** skip emoji that need a hidden "variation selector" (❄️, ☺️);
  they look different on iPhone and Android.

Then run the tests (below). They catch duplicates, an item in both lists,
and similar slips. They can't check meaning, so read your new entries twice.

### Cyber Hack content

Cyber puzzles live in `cyber_puzzles.py`:

| List | Puzzle | Shape of an entry |
|---|---|---|
| `SITES` | Real link | `{"name": "PayPal", "domain": "paypal.com", "real": ["paypal.com/signin", "developer.paypal.com"]}` |
| `SAFE_FILES` / `SCARY_SAFE_FILES` | Malware file | `("invoice", "pdf"),` (name, harmless extension) |
| `DANGEROUS_EXTENSIONS` | Malware file | `"scr": "a screensaver program",` |
| `WEAK_PASSWORDS` | Passwords | `("P@ssw0rd", "swapping a for @ and o for 0 fools nobody"),` |
| `PASSPHRASE_WORDS` | Passwords | plain words for the strong passphrases |
| `LOOKALIKES` | Lookalike characters | `("O", "0", "a capital O", "a zero", "mono"),` |

* **Sites:** the fake links are generated from `domain` with tricks
  (paypa1, rnicrosoft, paypal.com.verify-login.net, paypal-secure.com, a
  dropped letter), so you only write the real addresses. Every address in
  `real` must be on that domain; the test checks this.
* **Weak passwords:** 12 characters or fewer, and each needs a short reason
  (it's shown after a wrong answer). The strong ones are generated (long
  random strings or 4–5 word passphrases), so there's never a close call.
* **Lookalikes:** use `"mono"` for single characters (a monospace font tells
  0 from O and l from 1) and `"sans"` for pairs like rn/m that only look alike
  in a normal font.

## Run the tests

On any machine with Python 3:

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements-dev.txt
```

```bash
.venv/bin/python test_game.py
```

The tests:

* check every word list, and generate 200 puzzles of each type to confirm
  each has exactly one correct answer (also after a ghost Shuffle);
* unit-test the throw rules (with 3 alive a slow throw never goes back to
  the previous thrower; with 2 alive it always goes to the other player) and
  the award tie-breaking;
* start the server and play full games with 3 fake phones, including a
  mid-game disconnect and reconnect. They keep playing new games until
  they've seen a ghost haunt, fast and slow throws, every power-up used
  (including a Reflect) and the awards. That's usually one game.
* check that the fuse length never appears in any message sent to a phone:
  no fuse-like keys, no decimal numbers at all, and whole numbers only in
  known fields like `lives` and `round`;
* for Cyber Hack: check every list, generate 200 puzzles of each cyber type
  (exactly one right answer, re-checked independently, e.g. by working out
  from the domain which link is real), unit-test the rules (locked players
  can't be targeted, one hack at a time, the 20 s same-target cooldown,
  money never negative, bounty, final-minute double, ties), and play full
  3-player games with a 24-second test timer until they've seen an unlock,
  a successful hack, a traced hack, a bounty bonus, a final-minute double
  steal and the results. Then they switch the room back to Hot Potato and
  check it still starts.

The tests shorten the timers, so everything finishes in about 1–2 minutes.

## Phone notes

* Open the URL in Safari (iPhone) or Chrome (Android), portrait.
* Tap anything once before the game starts so sounds can play (iOS rule).
* Android phones vibrate on an explosion; iPhones flash red instead.
* The page asks the phone to keep the screen awake during a game (Screen
  Wake Lock). On older iOS versions without it, turn up auto-lock.
* Your seat is remembered on the phone, so a refresh or dropped connection
  puts you straight back in the game.
* Rooms with no activity for 30 minutes are deleted.
