"""
Puzzle generators and hand-written word lists for Hot Potato.

How puzzles work
----------------
Every generator returns a plain dict:

    {
        "type":        "color",            # which puzzle type
        "key":         "color:RED:BLUE:ink",  # used to avoid repeats in a game
        "instruction": "Tap the INK color",
        "display":     {...},              # extra data the phone needs to draw it
        "layout":      "grid2",            # how the buttons are arranged
        "options":     [{"id": "RED", "label": "RED", ...}, ...],
        "answer":      "BLUE",             # id of the ONE correct option
    }

The server keeps the full dict (including "answer") and only ever sends
`public_view(puzzle)` to the phone, which strips the answer and the key.
The phone sends back the id of the button that was tapped and the server
checks it. So nobody can cheat by reading the network traffic.

Adding content
--------------
Scroll down to the big lists in CAPITALS (SPELLING_WORDS, NOT_RULES, ...)
and add entries in the same shape. Then run `python test_game.py`: it
checks every list for obvious mistakes (duplicates, an answer that also
appears as a decoy, ...). The test can't check meaning, so make sure your
new entry really has exactly ONE right answer.
"""

import math
import random

# ---------------------------------------------------------------------------
# 1. COLOR TRAP
# ---------------------------------------------------------------------------
# Name -> hex color used for ink and for the buttons. Picked to be easy to
# tell apart on a dim phone screen at night.
COLORS = {
    "RED": "#ff3b3b",
    "BLUE": "#3b82ff",
    "GREEN": "#22c55e",
    "YELLOW": "#facc15",
    "PURPLE": "#b25cff",
}


def gen_color(rng):
    word, ink = rng.sample(list(COLORS), 2)          # always different
    mode = rng.choice(["ink", "word"])
    answer = ink if mode == "ink" else word
    # 4 buttons: the word color, the ink color, and 2 others.
    others = [c for c in COLORS if c not in (word, ink)]
    choices = [word, ink] + rng.sample(others, 2)
    rng.shuffle(choices)
    return {
        "type": "color",
        "key": f"color:{word}:{ink}:{mode}",
        "instruction": "Tap the INK color" if mode == "ink" else "Tap the WORD",
        "display": {"word": word, "ink": COLORS[ink]},
        "layout": "grid2",
        "options": [{"id": c, "label": c, "color": COLORS[c]} for c in choices],
        "answer": answer,
    }


# ---------------------------------------------------------------------------
# 2. ARROW TRAP
# ---------------------------------------------------------------------------
DIRECTIONS = {"left": "←", "up": "↑", "right": "→", "down": "↓"}


def gen_arrow(rng):
    arrow_dir, word_dir = rng.sample(list(DIRECTIONS), 2)   # always different
    mode = rng.choice(["arrow", "word"])
    answer = arrow_dir if mode == "arrow" else word_dir
    choices = list(DIRECTIONS)
    rng.shuffle(choices)
    return {
        "type": "arrow",
        "key": f"arrow:{arrow_dir}:{word_dir}:{mode}",
        "instruction": ("Where does the ARROW point?" if mode == "arrow"
                        else "What does the WORD say?"),
        "display": {"dir": arrow_dir, "word": word_dir.upper()},
        "layout": "grid2",
        "options": [{"id": d, "label": DIRECTIONS[d]} for d in choices],
        "answer": answer,
    }


# ---------------------------------------------------------------------------
# 3. SIZE TRAP
# ---------------------------------------------------------------------------
# Real-world size (roughly the longest dimension, in meters). Only the
# ORDER matters, and the generator only puts things side by side when one
# is at least 4x bigger than the next, so rough numbers are fine.
# Keep names short (max ~10 letters) so they fit on a phone when drawn huge.
REAL_SIZES = {
    "ATOM": 1e-10,
    "GERM": 1e-6,
    "FLEA": 0.002,
    "ANT": 0.004,
    "PEA": 0.008,
    "BEE": 0.015,
    "COIN": 0.025,
    "STRAWBERRY": 0.035,
    "MOUSE": 0.08,
    "PHONE": 0.15,
    "SHOE": 0.28,
    "CAT": 0.5,
    "PERSON": 1.7,
    "HORSE": 2.4,
    "CAR": 4.5,
    "BUS": 12,
    "WHALE": 25,
    "AIRPLANE": 65,
    "STADIUM": 250,
    "SKYSCRAPER": 450,
    "MOUNTAIN": 5000,
    "CITY": 30000,
    "MOON": 3.5e6,
    "EARTH": 1.3e7,
    "SUN": 1.4e9,
    "GALAXY": 1e21,
}
MIN_SIZE_GAP = math.log10(4)   # neighbors must differ by at least 4x


def gen_size(rng):
    names = list(REAL_SIZES)
    rng.shuffle(names)
    picked = []
    for name in names:
        size = math.log10(REAL_SIZES[name])
        if all(abs(size - math.log10(REAL_SIZES[p])) >= MIN_SIZE_GAP for p in picked):
            picked.append(name)
        if len(picked) == 4:
            break
    mode = rng.choice(["biggest", "smallest"])
    by_size = sorted(picked, key=lambda n: REAL_SIZES[n])
    answer = by_size[-1] if mode == "biggest" else by_size[0]
    # Drawn size is a lie: the answer is always drawn small-ish (scale 1 or 2
    # out of 4), the other three get the remaining scales at random. So the
    # biggest-looking word is never the answer.
    answer_scale = rng.choice([1, 2])
    other_scales = [s for s in (1, 2, 3, 4) if s != answer_scale]
    rng.shuffle(other_scales)
    scales = {}
    for name in picked:
        scales[name] = answer_scale if name == answer else other_scales.pop()
    rng.shuffle(picked)
    return {
        "type": "size",
        "key": f"size:{','.join(sorted(picked))}:{mode}",
        "instruction": f"Tap the {mode.upper()} in REAL LIFE",
        "display": {},
        "layout": "stack",
        "options": [{"id": n, "label": n, "scale": scales[n]} for n in picked],
        "answer": answer,
    }


# ---------------------------------------------------------------------------
# 4. SPOT THE IMPOSTOR
# ---------------------------------------------------------------------------
# Pairs of emoji that look alike at a glance but are clearly different when
# you look closely. Either one can be the "crowd" or the "impostor".
# Avoid emoji that need a variation selector (like ❄️ or ☺️): they render
# inconsistently between iPhone and Android.
EMOJI_PAIRS = [
    ("😀", "😃"),   # grinning: squinty eyes vs big round eyes
    ("🌲", "🌳"),   # evergreen vs round tree
    ("😐", "😑"),   # neutral (open eyes) vs expressionless (closed eyes)
    ("🙂", "🙃"),   # smile vs upside-down smile
    ("😺", "😸"),   # cat smile vs cat grin with squinty eyes
    ("🔒", "🔓"),   # locked vs unlocked
    ("🔉", "🔊"),   # speaker: 1 wave vs 3 waves
    ("🕐", "🕑"),   # one o'clock vs two o'clock
    ("🌕", "🌝"),   # full moon vs full moon with face
    ("🌑", "🌚"),   # new moon vs new moon with face
    ("😮", "😯"),   # open mouth vs hushed (raised eyebrows)
    ("😞", "😔"),   # disappointed vs pensive
    ("😗", "😙"),   # kissing vs kissing with smiling eyes
    ("🙈", "🙊"),   # see-no-evil vs speak-no-evil monkey
    ("🌍", "🌎"),   # globe: Europe/Africa vs Americas
    ("🍏", "🍎"),   # green apple vs red apple
    ("🌛", "🌜"),   # moon face facing right vs left
    ("💛", "🧡"),   # yellow heart vs orange heart
    ("📕", "📙"),   # red book vs orange book
    ("👍", "👎"),   # thumbs up vs thumbs down
    ("🌼", "🌻"),   # blossom vs sunflower
    ("😬", "😁"),   # grimace vs beaming grin
    ("🐵", "🙉"),   # monkey face vs hear-no-evil monkey
    ("🚶", "🏃"),   # walking vs running
    ("🔈", "🔇"),   # speaker vs muted speaker
    ("😊", "🥲"),   # smiling vs smiling with a tear
    ("🌘", "🌒"),   # waning crescent vs waxing crescent
    ("😅", "😄"),   # grin with sweat drop vs plain grin
]


def gen_emoji(rng):
    a, b = rng.choice(EMOJI_PAIRS)
    crowd, impostor = (a, b) if rng.random() < 0.5 else (b, a)
    odd_cell = rng.randrange(16)                # random position = shuffled
    options = []
    for i in range(16):
        options.append({"id": f"c{i}", "label": impostor if i == odd_cell else crowd})
    return {
        "type": "emoji",
        # Key on the pair (either way round) so a pair is used once per game.
        "key": "emoji:" + "".join(sorted([a, b])),
        "instruction": "Tap the one that's DIFFERENT",
        "display": {},
        "layout": "grid4",
        "options": options,
        "answer": f"c{odd_cell}",
    }


# ---------------------------------------------------------------------------
# 5. SPELLED RIGHT
# ---------------------------------------------------------------------------
# correct spelling -> 3 wrong spellings.
# Rule: none of the wrong ones may be an accepted spelling anywhere
# (so no British vs American pairs like judgment/judgement, license/licence,
# and no real words like "calender" (a paper-pressing machine) or "peace").
SPELLING_WORDS = {
    "definitely": ["definately", "definitly", "defenitely"],
    "separate": ["seperate", "separete", "seperete"],
    "necessary": ["neccessary", "necessery", "neccesary"],
    "rhythm": ["rythm", "rhythym", "rhytm"],
    "embarrass": ["embarass", "embarras", "emberrass"],
    "occurrence": ["occurence", "ocurrence", "occurrance"],
    "conscience": ["concience", "conscence", "consience"],
    "weird": ["wierd", "weerd", "wiered"],
    "receive": ["recieve", "receeve", "reseive"],
    "accommodate": ["accomodate", "acommodate", "accommadate"],
    "calendar": ["calandar", "calendur", "callendar"],
    "government": ["goverment", "govermant", "governmant"],
    "tomorrow": ["tommorow", "tomorow", "tommorrow"],
    "beginning": ["begining", "beginnig", "beggining"],
    "believe": ["beleive", "belive", "beleave"],
    "argument": ["arguement", "argumant", "arguemant"],
    "pronunciation": ["pronounciation", "pronunciaton", "pronounciasion"],
    "privilege": ["priviledge", "privelege", "privilige"],
    "millennium": ["millenium", "milennium", "millennuim"],
    "maintenance": ["maintainance", "maintenence", "maintanance"],
    "immediately": ["immediatly", "imediately", "immediatley"],
    "noticeable": ["noticable", "noticeble", "noticeabel"],
    "occasion": ["occassion", "ocasion", "ocassion"],
    "publicly": ["publically", "publicaly", "publicley"],
    "restaurant": ["restaraunt", "resturant", "restaurent"],
    "vacuum": ["vaccum", "vacume", "vaccuum"],
    "library": ["libary", "liberry", "librery"],
    "February": ["Febuary", "Februery", "Febrary"],
    "Wednesday": ["Wensday", "Wednsday", "Wedensday"],
    "address": ["adress", "addres", "adresss"],
    "successful": ["succesful", "sucessful", "successfull"],
    "truly": ["truely", "truley", "trully"],
    "grammar": ["grammer", "gramar", "grammor"],
    "acquire": ["aquire", "acquier", "aqcuire"],
    "existence": ["existance", "existense", "exsistence"],
    "independent": ["independant", "indepedent", "indipendent"],
    "guarantee": ["garantee", "guarentee", "guarrantee"],
    "questionnaire": ["questionaire", "questionnare", "questionairre"],
    "cemetery": ["cemetary", "cemetry", "cematery"],
    "harass": ["harrass", "harras", "haress"],
    "category": ["catagory", "categorie", "catergory"],
    "foreign": ["foriegn", "forein", "foreighn"],
}


def gen_spelling(rng):
    word = rng.choice(list(SPELLING_WORDS))
    choices = [word] + SPELLING_WORDS[word]
    rng.shuffle(choices)
    return {
        "type": "spelling",
        "key": f"spelling:{word}",
        "instruction": "Tap the CORRECT spelling",
        "display": {},
        "layout": "stack",
        # ids are opt0..opt3 so the id doesn't give away which one is right
        "options": [{"id": f"opt{i}", "label": w} for i, w in enumerate(choices)],
        "answer": f"opt{choices.index(word)}",
    }


# ---------------------------------------------------------------------------
# 6. NOT-THE-RULE
# ---------------------------------------------------------------------------
# "Tap the one that is NOT <rule>".
#   yes: things that DEFINITELY are <rule> (pick tricky ones: words with a
#        second meaning, or things people wrongly think don't count)
#   no:  things that DEFINITELY are not <rule> but feel like they might be
# The puzzle shows 3 random "yes" items + 1 random "no" item.
# Avoid anything debatable (tomato, Pluto, peanut, couscous, ...).
NOT_RULES = [
    {"rule": "an animal",
     "yes": ["Bat", "Seal", "Crane", "Mole", "Fly", "Mouse"],
     "no": ["Glove", "Brick", "Spoon"]},
    {"rule": "a bird",
     "yes": ["Robin", "Swift", "Crane", "Kite", "Swallow", "Jay"],
     "no": ["Bat", "Butterfly"]},
    {"rule": "a mammal",
     "yes": ["Whale", "Bat", "Dolphin", "Seal", "Walrus"],
     "no": ["Shark", "Penguin", "Ostrich"]},
    {"rule": "an insect",
     "yes": ["Ant", "Bee", "Beetle", "Moth", "Flea", "Ladybug"],
     "no": ["Spider", "Scorpion"]},
    {"rule": "a fish",
     "yes": ["Shark", "Tuna", "Eel", "Seahorse", "Salmon"],
     "no": ["Dolphin", "Whale", "Jellyfish", "Starfish"]},
    {"rule": "a reptile",
     "yes": ["Snake", "Turtle", "Lizard", "Crocodile", "Gecko"],
     "no": ["Frog", "Salamander", "Newt"]},
    {"rule": "a dinosaur",
     "yes": ["T. rex", "Triceratops", "Stegosaurus", "Velociraptor"],
     "no": ["Pterodactyl", "Mammoth"]},
    {"rule": "a dog breed",
     "yes": ["Boxer", "Pug", "Beagle", "Poodle", "Husky"],
     "no": ["Persian", "Siamese"]},
    {"rule": "a color",
     "yes": ["Salmon", "Navy", "Olive", "Coral", "Teal"],
     "no": ["Tuna", "Cod"]},
    {"rule": "a fruit",
     "yes": ["Date", "Kiwi", "Lime", "Orange", "Fig"],
     "no": ["Cabbage", "Celery"]},
    {"rule": "a citrus fruit",
     "yes": ["Lemon", "Lime", "Orange", "Grapefruit", "Tangerine"],
     "no": ["Mango", "Kiwi", "Pineapple"]},
    {"rule": "a planet",
     "yes": ["Mars", "Venus", "Mercury", "Saturn", "Neptune"],
     "no": ["Moon", "Sun"]},
    {"rule": "a country",
     "yes": ["Chad", "Jordan", "Cuba", "Malta", "Peru", "Georgia"],
     "no": ["Texas", "Dublin"]},
    {"rule": "a capital city",
     "yes": ["Paris", "Tokyo", "Ottawa", "Canberra", "Cairo"],
     "no": ["Sydney", "Toronto", "Istanbul"]},
    {"rule": "a US state",
     "yes": ["Georgia", "Washington", "Indiana", "Maine"],
     "no": ["Dakota", "Carolina"]},
    {"rule": "a continent",
     "yes": ["Asia", "Africa", "Europe", "Antarctica", "Australia"],
     "no": ["Greenland", "Arctic"]},
    {"rule": "an ocean",
     "yes": ["Pacific", "Atlantic", "Indian", "Arctic"],
     "no": ["Mediterranean", "Caribbean"]},
    {"rule": "a body part",
     "yes": ["Palm", "Temple", "Calf", "Sole", "Pupil"],
     "no": ["Pebble", "Branch"]},
    {"rule": "a bone",
     "yes": ["Femur", "Rib", "Skull", "Tibia", "Pelvis"],
     "no": ["Bicep", "Tendon"]},
    {"rule": "a musical instrument",
     "yes": ["Organ", "Harp", "Triangle", "Recorder", "Horn"],
     "no": ["Ladder", "Teapot"]},
    {"rule": "a sport",
     "yes": ["Squash", "Polo", "Fencing", "Boxing", "Golf"],
     "no": ["Picnic", "Pumpkin"]},
    {"rule": "a metal",
     "yes": ["Iron", "Tin", "Lead", "Mercury", "Copper"],
     "no": ["Glass", "Diamond", "Marble"]},
    {"rule": "a shape",
     "yes": ["Diamond", "Heart", "Star", "Kite", "Oval"],
     "no": ["Spoon", "Pillow"]},
    {"rule": "a tree",
     "yes": ["Oak", "Maple", "Pine", "Birch", "Willow", "Cedar"],
     "no": ["Moss", "Ivy"]},
    {"rule": "a chess piece",
     "yes": ["King", "Queen", "Bishop", "Knight", "Rook", "Pawn"],
     "no": ["Jack", "Prince", "Joker"]},
    {"rule": "a gemstone",
     "yes": ["Ruby", "Emerald", "Sapphire", "Opal", "Topaz"],
     "no": ["Granite", "Chalk"]},
    {"rule": "a cheese",
     "yes": ["Brie", "Cheddar", "Feta", "Gouda", "Swiss"],
     "no": ["Tofu", "Hummus"]},
    {"rule": "a pasta",
     "yes": ["Penne", "Shells", "Spaghetti", "Farfalle", "Ravioli"],
     "no": ["Risotto", "Paella"]},
    {"rule": "a language",
     "yes": ["Spanish", "Dutch", "Hindi", "Swahili", "Greek"],
     "no": ["Mexican", "Swiss", "Austrian"]},
    {"rule": "a currency",
     "yes": ["Dollar", "Euro", "Yen", "Peso", "Pound"],
     "no": ["Ounce", "Mile"]},
    {"rule": "a Beatle",
     "yes": ["John", "Paul", "George", "Ringo"],
     "no": ["Mick", "Elvis"]},
    {"rule": "a hat",
     "yes": ["Beret", "Fedora", "Beanie", "Bowler", "Sombrero"],
     "no": ["Poncho", "Scarf"]},
    {"rule": "a liquid at room temperature",
     "yes": ["Water", "Mercury", "Vinegar", "Oil"],
     "no": ["Ice", "Salt", "Sand"]},
]


def gen_not_rule(rng):
    entry = rng.choice(NOT_RULES)
    yes = rng.sample(entry["yes"], 3)
    odd = rng.choice(entry["no"])
    choices = yes + [odd]
    rng.shuffle(choices)
    return {
        "type": "notrule",
        "key": f"notrule:{entry['rule']}",
        "instruction": f"Tap the one that is NOT {entry['rule']}",
        "display": {},
        "layout": "stack",          # stacked: some words are long (Mediterranean)
        "options": [{"id": f"opt{i}", "label": w} for i, w in enumerate(choices)],
        "answer": f"opt{choices.index(odd)}",
    }


# ---------------------------------------------------------------------------
# 7. ODD RHYME
# ---------------------------------------------------------------------------
# rhymes: words that all rhyme with each other (American English).
#         The FIRST one is the "look-alike" and is always shown, because the
#         odd word is spelled like it.
# odd:    words that look like they should rhyme but don't.
# Avoid words with two pronunciations (read, lead, tear, wind, bow, row,
# live, dove, close, does, root, soot...).
ODD_RHYMES = [
    {"rhymes": ["dough", "though", "sew", "toe", "show"],
     "odd": ["cough", "tough", "through", "bough"]},
    {"rhymes": ["tough", "rough", "enough", "stuff", "puff"],
     "odd": ["dough", "cough", "though", "bough"]},
    {"rhymes": ["through", "threw", "blue", "shoe", "true"],
     "odd": ["though", "tough", "dough", "bough"]},
    {"rhymes": ["food", "mood", "brood", "rude", "chewed"],
     "odd": ["good", "blood", "hood"]},
    {"rhymes": ["bear", "pear", "wear", "chair", "hair"],
     "odd": ["hear", "near", "gear"]},
    {"rhymes": ["hear", "near", "fear", "beer", "deer"],
     "odd": ["bear", "pear", "wear"]},
    {"rhymes": ["cow", "how", "now", "wow", "plow"],
     "odd": ["low", "snow", "blow", "show"]},
    {"rhymes": ["love", "glove", "shove", "above"],
     "odd": ["move", "prove", "stove", "cove"]},
    {"rhymes": ["nose", "rose", "hose", "goes", "toes"],
     "odd": ["lose", "whose", "dose"]},
    {"rhymes": ["head", "bread", "dead", "said", "fed"],
     "odd": ["bead", "knead", "plead"]},
    {"rhymes": ["mint", "hint", "print", "lint", "tint"],
     "odd": ["pint"]},
    {"rhymes": ["five", "dive", "hive", "drive", "alive"],
     "odd": ["give"]},
    {"rhymes": ["most", "host", "post", "toast", "ghost"],
     "odd": ["cost", "lost", "frost"]},
    {"rhymes": ["cost", "lost", "frost", "tossed", "bossed"],
     "odd": ["most", "host", "post", "ghost"]},
    {"rhymes": ["card", "hard", "yard", "guard", "lard"],
     "odd": ["ward", "reward"]},
    {"rhymes": ["paid", "maid", "laid", "made", "shade"],
     "odd": ["said", "plaid"]},
    {"rhymes": ["home", "dome", "foam", "roam", "comb"],
     "odd": ["come", "some"]},
    {"rhymes": ["mother", "brother", "other", "smother"],
     "odd": ["bother"]},
    {"rhymes": ["book", "cook", "look", "hook", "took"],
     "odd": ["spook"]},
    {"rhymes": ["boot", "shoot", "hoot", "fruit", "suit"],
     "odd": ["foot"]},
    {"rhymes": ["few", "new", "dew", "blue", "chew"],
     "odd": ["sew"]},
    {"rhymes": ["care", "dare", "share", "fair", "stare"],
     "odd": ["are"]},
    {"rhymes": ["bone", "cone", "phone", "stone", "loan"],
     "odd": ["done", "gone", "none", "one"]},
    {"rhymes": ["poll", "roll", "toll", "bowl", "goal"],
     "odd": ["doll"]},
    {"rhymes": ["pull", "full", "bull", "wool"],
     "odd": ["dull", "gull", "hull"]},
    {"rhymes": ["cord", "lord", "ford", "board", "sword"],
     "odd": ["word"]},
    {"rhymes": ["fork", "cork", "pork", "stork"],
     "odd": ["work"]},
    {"rhymes": ["storm", "form", "norm", "warm"],
     "odd": ["worm"]},
    {"rhymes": ["cash", "dash", "rash", "mash", "crash"],
     "odd": ["wash", "squash"]},
    {"rhymes": ["ant", "pant", "plant", "slant"],
     "odd": ["want"]},
    {"rhymes": ["town", "down", "gown", "crown", "brown"],
     "odd": ["blown", "grown", "shown", "known"]},
    {"rhymes": ["they", "grey", "prey", "hay", "play"],
     "odd": ["key"]},
    {"rhymes": ["toes", "goes", "hoes", "rose", "nose"],
     "odd": ["shoes", "canoes"]},
    {"rhymes": ["beak", "leak", "speak", "week", "cheek"],
     "odd": ["break", "steak"]},
]


def gen_rhyme(rng):
    entry = rng.choice(ODD_RHYMES)
    anchor = entry["rhymes"][0]
    shown = [anchor] + rng.sample(entry["rhymes"][1:], 2)
    odd = rng.choice(entry["odd"])
    choices = shown + [odd]
    rng.shuffle(choices)
    return {
        "type": "rhyme",
        "key": f"rhyme:{anchor}:{','.join(entry['odd'])}",
        "instruction": "3 of these RHYME. Tap the one that DOESN'T",
        "display": {},
        "layout": "grid2",
        "options": [{"id": f"opt{i}", "label": w} for i, w in enumerate(choices)],
        "answer": f"opt{choices.index(odd)}",
    }


# ---------------------------------------------------------------------------
# Picking a puzzle
# ---------------------------------------------------------------------------
GENERATORS = {
    "color": gen_color,
    "arrow": gen_arrow,
    "size": gen_size,
    "emoji": gen_emoji,
    "spelling": gen_spelling,
    "notrule": gen_not_rule,
    "rhyme": gen_rhyme,
}
EASY_TYPES = ["color", "arrow", "emoji"]   # rounds 1-2
ALL_TYPES = list(GENERATORS)               # round 3 onwards


def make_puzzle(round_num, used_keys, last_type=None, rng=random):
    """Return a new puzzle that hasn't been used this game.

    used_keys: a set of puzzle keys already shown this game (we add to it).
    last_type: type of the previous puzzle, so we avoid two in a row.
    """
    types = EASY_TYPES if round_num <= 2 else ALL_TYPES
    candidates = [t for t in types if t != last_type] or types
    rng.shuffle(candidates)
    candidates = candidates + [t for t in types if t not in candidates]

    for puzzle_type in candidates:
        # Try a few times to find an unused variant of this type.
        for _ in range(40):
            puzzle = GENERATORS[puzzle_type](rng)
            if puzzle["key"] not in used_keys:
                used_keys.add(puzzle["key"])
                return puzzle

    # Everything is used up (a VERY long game): forget history and go again.
    used_keys.clear()
    puzzle = GENERATORS[candidates[0]](rng)
    used_keys.add(puzzle["key"])
    return puzzle


def shuffle_options(puzzle, rng=random):
    """Ghost "Shuffle" haunt: move the buttons around.

    Only the ORDER of puzzle["options"] changes. Each option keeps its id and
    puzzle["answer"] is an id, so the correct answer can't change.
    """
    options = puzzle["options"]
    if len(options) < 2:
        return
    # Compare labels, not ids: in the emoji grid 15 buttons look the same, so
    # it only LOOKS shuffled if the impostor actually moved.
    before = [o["label"] for o in options]
    while [o["label"] for o in options] == before:  # make sure it visibly moves
        rng.shuffle(options)


def public_view(puzzle, puzzle_id):
    """The part of a puzzle that is safe to send to a phone (no answer)."""
    return {
        "id": puzzle_id,
        "type": puzzle["type"],
        "instruction": puzzle["instruction"],
        "display": puzzle["display"],
        "layout": puzzle["layout"],
        "options": puzzle["options"],
    }
