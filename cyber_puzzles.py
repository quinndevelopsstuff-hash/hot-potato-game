"""
Puzzle generators and hand-written lists for the Cyber Hack mode.

Same rules as the Hot Potato puzzles (see puzzles.py):
  * 2–4 seconds to solve, with a trap that's obvious once you see it
  * no math, no typing, tap buttons only
  * the server generates AND checks every puzzle; phones only get
    `public_view(...)` (no answer)
  * exactly one correct answer, buttons shuffled every time
  * no repeats within a game (each puzzle has a "key")

Cyber puzzles also carry a "why": a one-line explanation the phone shows
after a WRONG answer, so players learn the trick. Some puzzles explain each
wrong option separately ("explain": {option_id: "..."}), others have one
general "why" line.

Adding content
--------------
Edit the lists in CAPITALS below, keeping the same shape, then run
`python test_game.py`. The test re-checks every puzzle independently (for
example it re-derives which link is real from the domain), but it can't
judge meaning: make sure new entries are clear-cut.
"""

import random
import string

import puzzles   # we reuse the Hot Potato color and arrow traps


# ---------------------------------------------------------------------------
# 1. REAL LINK
# ---------------------------------------------------------------------------
# Each site: the name we show, its real domain, and 2+ REAL addresses on that
# same domain (subdomains or pages). Fakes are generated from the domain by
# the tricks below, so they can never accidentally be real.
SITES = [
    {"name": "Google", "domain": "google.com", "real": ["mail.google.com", "accounts.google.com", "google.com/maps"]},
    {"name": "PayPal", "domain": "paypal.com", "real": ["paypal.com/signin", "developer.paypal.com"]},
    {"name": "Apple", "domain": "apple.com", "real": ["support.apple.com", "apple.com/iphone"]},
    {"name": "Microsoft", "domain": "microsoft.com", "real": ["support.microsoft.com", "learn.microsoft.com"]},
    {"name": "Amazon", "domain": "amazon.com", "real": ["aws.amazon.com", "music.amazon.com"]},
    {"name": "Netflix", "domain": "netflix.com", "real": ["help.netflix.com", "netflix.com/browse"]},
    {"name": "Instagram", "domain": "instagram.com", "real": ["help.instagram.com", "instagram.com/explore"]},
    {"name": "Facebook", "domain": "facebook.com", "real": ["m.facebook.com", "business.facebook.com"]},
    {"name": "YouTube", "domain": "youtube.com", "real": ["m.youtube.com", "studio.youtube.com"]},
    {"name": "GitHub", "domain": "github.com", "real": ["gist.github.com", "docs.github.com"]},
    {"name": "Spotify", "domain": "spotify.com", "real": ["open.spotify.com", "support.spotify.com"]},
    {"name": "Discord", "domain": "discord.com", "real": ["support.discord.com", "discord.com/app"]},
    {"name": "Twitch", "domain": "twitch.tv", "real": ["dev.twitch.tv", "twitch.tv/directory"]},
    {"name": "Reddit", "domain": "reddit.com", "real": ["old.reddit.com", "reddit.com/r/all"]},
    {"name": "LinkedIn", "domain": "linkedin.com", "real": ["linkedin.com/jobs", "linkedin.com/feed"]},
    {"name": "Dropbox", "domain": "dropbox.com", "real": ["help.dropbox.com", "dropbox.com/login"]},
    {"name": "Steam", "domain": "steampowered.com", "real": ["store.steampowered.com", "help.steampowered.com"]},
    {"name": "Roblox", "domain": "roblox.com", "real": ["create.roblox.com", "roblox.com/games"]},
    {"name": "eBay", "domain": "ebay.com", "real": ["signin.ebay.com", "ebay.com/deals"]},
    {"name": "Wikipedia", "domain": "wikipedia.org", "real": ["en.wikipedia.org", "de.wikipedia.org"]},
    {"name": "Yahoo", "domain": "yahoo.com", "real": ["mail.yahoo.com", "news.yahoo.com"]},
    {"name": "Adobe", "domain": "adobe.com", "real": ["helpx.adobe.com", "account.adobe.com"]},
    {"name": "Zoom", "domain": "zoom.us", "real": ["zoom.us/signin", "zoom.us/join"]},
    {"name": "Chase", "domain": "chase.com", "real": ["secure.chase.com", "chase.com/personal"]},
    {"name": "Walmart", "domain": "walmart.com", "real": ["walmart.com/cart", "walmart.com/account"]},
    {"name": "Nintendo", "domain": "nintendo.com", "real": ["accounts.nintendo.com", "nintendo.com/store"]},
    {"name": "PlayStation", "domain": "playstation.com", "real": ["store.playstation.com", "playstation.com/en-us"]},
    {"name": "TikTok", "domain": "tiktok.com", "real": ["ads.tiktok.com", "tiktok.com/explore"]},
    {"name": "Slack", "domain": "slack.com", "real": ["app.slack.com", "slack.com/help"]},
]

# Letters that have a digit lookalike: o→0, l→1, i→1, e→3, s→5
DIGIT_SWAPS = {"o": "0", "l": "1", "i": "1", "e": "3", "s": "5"}
LETTER_NAMES = {"o": "the letter o", "l": "a lowercase L", "i": "the letter i",
                "e": "the letter e", "s": "the letter s"}
# Letters that 2 other letters can fake: m→rn, w→vv, d→cl
COMBO_SWAPS = {"m": "rn", "w": "vv", "d": "cl"}
# Words scammers glue onto real names
SCAM_WORDS = ["login", "verify", "secure", "account", "support", "update", "help"]
SCAM_TLDS = ["net", "info", "io", "co", "xyz", "site"]


def host_of(url):
    """The part before the first slash: 'paypal.com/signin' -> 'paypal.com'."""
    return url.split("/", 1)[0]


def is_real_url(url, domain):
    """A URL belongs to the site if its host IS the domain or ends in '.domain'."""
    host = host_of(url)
    return host == domain or host.endswith("." + domain)


def make_fakes(site, rng):
    """Every trick we can apply to this site: list of (fake_url, why)."""
    domain = site["domain"]
    name, tld = domain.split(".", 1)          # "paypal", "com"
    fakes = []

    # Digit lookalike: paypal -> paypa1
    spots = [i for i, ch in enumerate(name) if ch in DIGIT_SWAPS]
    if spots:
        i = rng.choice(spots)
        ch = name[i]
        fake = name[:i] + DIGIT_SWAPS[ch] + name[i + 1:]
        fakes.append((f"{fake}.{tld}",
                      f"{fake} uses the number {DIGIT_SWAPS[ch]}, not {LETTER_NAMES[ch]}"))

    # Two letters faking one: microsoft -> rnicrosoft
    spots = [i for i, ch in enumerate(name) if ch in COMBO_SWAPS]
    if spots:
        i = rng.choice(spots)
        ch = name[i]
        fake = name[:i] + COMBO_SWAPS[ch] + name[i + 1:]
        fakes.append((f"{fake}.{tld}", f"'{COMBO_SWAPS[ch]}' is pretending to be '{ch}' in {fake}"))

    # Real name as a prefix of a scam site: paypal.com.verify-account.net
    word1, word2 = rng.sample(SCAM_WORDS, 2)
    evil = f"{word1}-{word2}.{rng.choice(SCAM_TLDS)}"
    fakes.append((f"{domain}.{evil}", f"the real site there is {evil}, '{domain}' is just a prefix"))

    # Extra word with a hyphen: paypal-secure.com
    word = rng.choice(SCAM_WORDS)
    fakes.append((f"{name}-{word}.{tld}", f"{name}-{word}.{tld} is a different site from {domain}"))
    fakes.append((f"{word}-{name}.{tld}", f"{word}-{name}.{tld} is a different site from {domain}"))

    # Typo: drop one letter (not the first): google -> gogle
    i = rng.randrange(1, len(name))
    typo = name[:i] + name[i + 1:]
    if typo != name:
        fakes.append((f"{typo}.{tld}", f"{typo} is misspelled, the real one is {domain}"))

    # Never return something that's actually on the real domain.
    return [(u, w) for u, w in fakes if not is_real_url(u, domain)]


def gen_link(rng):
    site = rng.choice(SITES)
    domain = site["domain"]
    fakes = make_fakes(site, rng)
    rng.shuffle(fakes)
    mode = rng.choice(["real", "fake"])
    explain = {}

    if mode == "real":
        # 1 real (the plain domain) + 3 fakes: tap the real one.
        picked = fakes[:3]
        choices = [domain] + [u for u, _ in picked]
        for u, w in picked:
            explain[u] = w
        answer_url = domain
        instruction = f"Which link is REALLY {site['name']}?"
        trick = "+".join(sorted(w.split()[0] for _, w in picked))
    else:
        # 3 real addresses + 1 fake: tap the fake one.
        reals = rng.sample([domain, "www." + domain] + site["real"], 3)
        fake_url, fake_why = fakes[0]
        choices = reals + [fake_url]
        for u in reals:
            explain[u] = f"{u} is really {site['name']}. The fake was {fake_url}: {fake_why}"
        answer_url = fake_url
        instruction = f"Which {site['name']} link is FAKE?"
        trick = fake_why.split()[0]

    rng.shuffle(choices)
    ids = {u: f"opt{i}" for i, u in enumerate(choices)}
    return {
        "type": "link",
        "key": f"link:{domain}:{mode}:{trick}",
        "instruction": instruction,
        "display": {},
        "layout": "stack",
        "options": [{"id": ids[u], "label": u} for u in choices],
        "answer": ids[answer_url],
        "explain": {ids[u]: w for u, w in explain.items()},
        "why": f"The real {site['name']} lives on {domain}",
        "meta": {"domain": domain, "mode": mode},   # server-only, used by the test
    }


# ---------------------------------------------------------------------------
# 2. MALWARE FILE
# ---------------------------------------------------------------------------
# Ordinary file names with the extension they'd normally have.
SAFE_FILES = [
    ("invoice", "pdf"), ("photo", "jpg"), ("resume", "docx"), ("notes", "txt"),
    ("homework", "docx"), ("receipt", "pdf"), ("vacation", "png"), ("budget", "xlsx"),
    ("contract", "pdf"), ("report", "pdf"), ("song", "mp3"), ("essay", "docx"),
    ("schedule", "xlsx"), ("ticket", "pdf"), ("menu", "pdf"), ("flyer", "png"),
    ("scan", "pdf"), ("selfie", "jpg"), ("party_pics", "jpg"), ("tax_return", "pdf"),
    ("meeting_notes", "txt"), ("boarding_pass", "pdf"), ("recipe", "txt"), ("slides", "pptx"),
    ("screenshot", "png"), ("coupon", "pdf"), ("lecture", "mp4"), ("podcast", "mp3"),
    ("grades", "xlsx"), ("map", "png"),
]
# Harmless files with scary names: the trap is judging by the name.
SCARY_SAFE_FILES = [
    ("VIRUS_scan_results", "pdf"), ("hacked_passwords_list", "txt"), ("trojan_horse_essay", "docx"),
    ("malware_notes", "txt"), ("DELETE_ME", "jpg"), ("system32_backup", "png"),
    ("WARNING_do_not_open", "txt"), ("ransom_note_prop", "pdf"), ("spyware_report", "pdf"),
    ("hacker_movie", "mp4"),
]
# Extensions that run code on Windows. Hidden behind a fake ".pdf" they look harmless.
DANGEROUS_EXTENSIONS = {
    "exe": "a program",
    "scr": "a screensaver program",
    "bat": "a batch script",
    "js": "a script",
    "vbs": "a VBScript program",
    "cmd": "a command script",
    "msi": "an installer",
}
SAFE_EXTENSIONS = {"pdf", "jpg", "png", "txt", "docx", "xlsx", "pptx", "mp3", "mp4"}


def gen_file(rng):
    mode = rng.choice(["danger", "safe"])
    pool = rng.sample(SAFE_FILES, 4)
    scary = rng.sample(SCARY_SAFE_FILES, 2)

    def disguise(base, ext):
        bad = rng.choice(list(DANGEROUS_EXTENSIONS))
        return f"{base}.{ext}.{bad}", bad

    explain = {}
    if mode == "danger":
        # 3 safe (maybe scary-named) + 1 dangerous: tap the dangerous one.
        n_scary = rng.randint(0, 2)               # 0-2 of the safe ones get scary names
        safe = [f"{b}.{e}" for b, e in pool[:3 - n_scary]] + \
               [f"{b}.{e}" for b, e in scary[:n_scary]]
        base, ext = pool[3]
        bad_name, bad_ext = disguise(base, ext)
        choices = safe + [bad_name]
        answer = bad_name
        for s in safe:
            explain[s] = f"{s} is a harmless .{s.rsplit('.', 1)[1]}. {bad_name} is really {DANGEROUS_EXTENSIONS[bad_ext]} (.{bad_ext})"
        instruction = "Which file is DANGEROUS?"
        key = f"file:danger:{base}:{bad_ext}"
    else:
        # 3 dangerous + 1 safe: tap the one that's safe to open.
        bads = [disguise(b, e) for b, e in pool[:3]]
        safe_base, safe_ext = rng.choice([pool[3], scary[0]])
        safe_name = f"{safe_base}.{safe_ext}"
        choices = [b for b, _ in bads] + [safe_name]
        answer = safe_name
        for b, bad_ext in bads:
            explain[b] = f"{b} ends in .{bad_ext}: it's {DANGEROUS_EXTENSIONS[bad_ext]}, not a .{b.split('.')[-2]}"
        instruction = "Which file is SAFE to open?"
        key = f"file:safe:{safe_base}:{','.join(sorted(b for b, _ in bads))}"

    rng.shuffle(choices)
    ids = {c: f"opt{i}" for i, c in enumerate(choices)}
    return {
        "type": "file",
        "key": key,
        "instruction": instruction,
        "display": {},
        "layout": "stack",
        "options": [{"id": ids[c], "label": c} for c in choices],
        "answer": ids[answer],
        "explain": {ids[c]: w for c, w in explain.items()},
        "why": "Only the LAST extension counts: .pdf.exe is a program",
        "meta": {"mode": mode},
    }


# ---------------------------------------------------------------------------
# 3. WEAKEST / STRONGEST PASSWORD
# ---------------------------------------------------------------------------
# Weak passwords that LOOK fancy (symbols, capitals, numbers) but are on every
# hacker's list. Each has a short reason. All are 12 characters or fewer.
WEAK_PASSWORDS = [
    ("Password1!", "'Password' plus 1! is one of the most guessed passwords"),
    ("P@ssw0rd", "swapping a for @ and o for 0 fools nobody"),
    ("Summer2024!", "season + year + ! is a classic pattern"),
    ("qwerty123", "it's just the top row of the keyboard"),
    ("iloveyou!", "one of the most common passwords ever"),
    ("Admin@123", "admin + 123 is tried first"),
    ("letmein1", "a famously common password"),
    ("Welcome1!", "'Welcome1' is on every leaked list"),
    ("Dragon99", "a common word + 2 digits cracks in seconds"),
    ("abc123ABC", "abc123 repeated is still abc123"),
    ("Football1", "a common word with a capital and 1"),
    ("Monkey123!", "a common word + 123"),
    ("Pa$$word", "symbols swapped into 'password' don't help"),
    ("Qwerty!1", "keyboard pattern + !1"),
    ("Zxcvbnm1", "it's just the bottom row of the keyboard"),
    ("Sunshine1!", "a common word + 1!"),
    ("Princess12", "a common word + 2 digits"),
    ("Batman2023", "a hero name + year"),
    ("Hello123!", "a greeting + 123"),
    ("1q2w3e4r", "a zig-zag keyboard pattern"),
    ("Passw0rd!", "still 'password'"),
    ("Charlie1!", "a common name + 1!"),
    ("Starwars1", "a movie + 1"),
    ("Iloveyou2", "a common phrase + 1 digit"),
    ("Spring2025", "season + year"),
    ("Secret123", "'secret' is the first thing hackers try"),
    ("Master!1", "a common word with !1"),
    ("Pokemon1!", "a popular word + 1!"),
    ("Baseball7", "a common word + 1 digit"),
    ("Shadow123", "a common word + 123"),
    ("Login2024!", "login + year"),
    ("Michael1!", "a common name + 1!"),
]
# Words for strong passphrases (4–5 random words = very hard to guess).
PASSPHRASE_WORDS = [
    "maple", "tractor", "violin", "ocean", "pickle", "glacier", "lantern", "cactus",
    "velvet", "rocket", "walrus", "pepper", "canyon", "orbit", "falcon", "marble",
    "noodle", "thunder", "saddle", "comet", "biscuit", "harbor", "pumpkin", "zipper",
    "meadow", "anchor", "quartz", "tornado", "waffle", "sparrow", "copper", "jungle",
    "igloo", "pretzel", "summit", "kettle", "badger", "nebula", "mango", "bonfire",
]
RANDOM_CHARS = string.ascii_letters + string.digits + "!#$%&*?@^~"


def strong_password(rng):
    """A clearly strong password: a long passphrase or a long random string."""
    if rng.random() < 0.5:
        words = rng.sample(PASSPHRASE_WORDS, rng.choice([4, 5]))
        return rng.choice(["-", ".", "_"]).join(words)
    return "".join(rng.choice(RANDOM_CHARS) for _ in range(rng.choice([16, 18, 20])))


def gen_password(rng):
    mode = rng.choice(["weakest", "strongest"])
    explain = {}
    if mode == "weakest":
        weak, reason = rng.choice(WEAK_PASSWORDS)
        strongs = set()
        while len(strongs) < 3:
            strongs.add(strong_password(rng))
        choices = [weak] + list(strongs)
        answer = weak
        for s in strongs:
            explain[s] = f"{s} is long and random. The weak one was {weak}: {reason}"
        key = f"password:weakest:{weak}"
        instruction = "Tap the WEAKEST password"
    else:
        weaks = rng.sample(WEAK_PASSWORDS, 3)
        strong = strong_password(rng)
        choices = [w for w, _ in weaks] + [strong]
        answer = strong
        for w, reason in weaks:
            explain[w] = f"{w}: {reason}"
        key = "password:strongest:" + ",".join(sorted(w for w, _ in weaks))
        instruction = "Tap the STRONGEST password"

    rng.shuffle(choices)
    ids = {c: f"opt{i}" for i, c in enumerate(choices)}
    return {
        "type": "password",
        "key": key,
        "instruction": instruction,
        "display": {},
        "layout": "stack",
        "options": [{"id": ids[c], "label": c} for c in choices],
        "answer": ids[answer],
        "explain": {ids[c]: w for c, w in explain.items()},
        "why": "Length beats symbols: long random phrases are strongest",
        "meta": {"mode": mode},
    }


# ---------------------------------------------------------------------------
# 4. LOOKALIKE CHARACTERS
# ---------------------------------------------------------------------------
# (a, b, how to describe a, how to describe b, font)
# "mono" pairs are drawn in a monospace font, where they differ (0 has a dot
# or slash, l has a foot...). "sans" pairs like rn/m only work in a normal
# font: in monospace "rn" would be twice as wide.
LOOKALIKES = [
    ("O", "0", "a capital O", "a zero", "mono"),
    ("l", "1", "a lowercase L", "a one", "mono"),
    ("I", "l", "a capital i", "a lowercase L", "mono"),
    ("5", "S", "a five", "a capital S", "mono"),
    ("8", "B", "an eight", "a capital B", "mono"),
    ("2", "Z", "a two", "a capital Z", "mono"),
    ("Q", "O", "a capital Q", "a capital O", "mono"),
    ("u", "v", "a u", "a v", "mono"),
    ("C", "G", "a C", "a G", "mono"),
    ("E", "F", "an E", "an F", "mono"),
    ("P", "R", "a P", "an R", "mono"),
    ("i", "j", "an i", "a j", "mono"),
    ("n", "h", "an n", "an h", "mono"),
    ("c", "e", "a c", "an e", "mono"),
    (";", ":", "a semicolon", "a colon", "mono"),
    (",", ".", "a comma", "a period", "mono"),
    ("6", "b", "a six", "a lowercase b", "mono"),
    ("9", "g", "a nine", "a g", "mono"),
    ("1", "7", "a one", "a seven", "mono"),
    ("M", "N", "an M", "an N", "mono"),
    ("V", "Y", "a V", "a Y", "mono"),
    ("p", "q", "a p", "a q", "mono"),
    ("d", "b", "a d", "a b", "mono"),
    ("U", "V", "a U", "a V", "mono"),
    ("rn", "m", "'rn' (r + n)", "an m", "sans"),
    ("vv", "w", "'vv' (two v's)", "a w", "sans"),
    ("cl", "d", "'cl' (c + l)", "a d", "sans"),
]


def gen_chars(rng):
    a, b, a_desc, b_desc, font = rng.choice(LOOKALIKES)
    if rng.random() < 0.5:
        crowd, odd, crowd_desc, odd_desc = a, b, a_desc, b_desc
    else:
        crowd, odd, crowd_desc, odd_desc = b, a, b_desc, a_desc
    odd_cell = rng.randrange(16)
    return {
        "type": "chars",
        "key": f"chars:{crowd}:{odd}",
        "instruction": "Find the ODD character",
        "display": {"font": font},
        "layout": "grid4",
        "options": [{"id": f"c{i}", "label": odd if i == odd_cell else crowd} for i in range(16)],
        "answer": f"c{odd_cell}",
        "explain": {},
        "why": f"Odd one: {odd_desc}. Everything else: {crowd_desc}",
        "meta": {},
    }


# ---------------------------------------------------------------------------
# 5. TERMINAL COLOR + ARROW TRAPS (reused from Hot Potato)
# ---------------------------------------------------------------------------
def gen_term_color(rng):
    p = puzzles.gen_color(rng)
    word = p["display"]["word"]
    ink = next(n for n, h in puzzles.COLORS.items() if h == p["display"]["ink"])
    p.update(type="color", explain={}, meta={},
             why=f"The word said {word} but the ink was {ink}")
    p["key"] = "cy-" + p["key"]
    return p


def gen_term_arrow(rng):
    p = puzzles.gen_arrow(rng)
    p.update(type="arrow", explain={}, meta={},
             why=f"The arrow pointed {p['display']['dir']} but the word said {p['display']['word'].lower()}")
    p["key"] = "cy-" + p["key"]
    return p


# ---------------------------------------------------------------------------
# Picking a puzzle
# ---------------------------------------------------------------------------
GENERATORS = {
    "link": gen_link,
    "file": gen_file,
    "password": gen_password,
    "chars": gen_chars,
    "color": gen_term_color,
    "arrow": gen_term_arrow,
}


def make_puzzle(used_keys, last_type=None, rng=random):
    """A new cyber puzzle this player hasn't seen this game (adds to used_keys)."""
    types = list(GENERATORS)
    candidates = [t for t in types if t != last_type] or types
    rng.shuffle(candidates)
    for puzzle_type in candidates:
        for _ in range(40):
            puzzle = GENERATORS[puzzle_type](rng)
            if puzzle["key"] not in used_keys:
                used_keys.add(puzzle["key"])
                return puzzle
    used_keys.clear()                     # a VERY long game: start over
    puzzle = GENERATORS[candidates[0]](rng)
    used_keys.add(puzzle["key"])
    return puzzle


def public_view(puzzle, puzzle_id):
    """Safe to send to a phone: no answer, no explanations, no meta."""
    return {
        "id": puzzle_id,
        "type": puzzle["type"],
        "instruction": puzzle["instruction"],
        "display": puzzle["display"],
        "layout": puzzle["layout"],
        "options": puzzle["options"],
    }


def explain_wrong(puzzle, choice):
    """The one-line 'why' shown after a wrong tap."""
    return puzzle["explain"].get(choice) or puzzle["why"]
