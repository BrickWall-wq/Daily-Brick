# Daily Brick: makes today's short social video with 3D Brix, plus captions for every platform.
# Usage: python3 daily.py stats.json OUT_DIR VOICE.onnx
# stats.json: {"total": 455, "users": 43, "best_streak": 27, "today": 24, "next": 500, "towers_built": 6, "towers_free": 5, "date": "2026-11-30"}
# Business challenge (Carel, 18 Dec): add "versus": {"a","b","score_a","score_b","people_a","people_b","days_left","prize","slug_a","slug_b","ended"}
# and ordinary days (not Mon/Sat/Sun or a milestone) become a challenge video; captions carry each team's link.
import sys, os, json, math, random, subprocess, textwrap, wave, asyncio, threading, http.server, functools, socket
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
KIT = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, KIT)
from vlib import W, H, FPS, clamp, ease_out_back, ease_out, text_sprite, put, brick_sprite, sparkle, flame, font

STATS, OUT, VOICE = json.load(open(sys.argv[1])), sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)
NAVY = (9, 24, 38); MINT = (95, 214, 196); CORAL = (255, 122, 92); CREAM = (255, 246, 232); GOLD = (246, 196, 64); INK = (8, 22, 26); RED = (226, 40, 52); WA = (37, 211, 102)
SITE = 'daily-brick.com'
# Brix (the 3D presenter) is switched off for now at the owner's request; DB_BRIX=1 brings him back
SHOW_BRIX = os.environ.get('DB_BRIX') == '1'
DY = 0 if SHOW_BRIX else 330   # without Brix, the on-screen text sits lower, nearer the middle of the frame

# ---------------- today's theme ----------------
s = STATS; total, nxt = s['total'], s['next']; left = max(0, nxt - total)
day = int(s['date'].replace('-', '')) if 'date' in s else 0
import datetime
DT = datetime.date.fromisoformat(s['date']) if 'date' in s else datetime.date.today()
WD = DT.weekday()   # 0 = Monday
# the weekly secret word: fun South African words, a new one every week
WORDS = ['LEKKER', 'BRAAI', 'HOWZIT', 'YEBO', 'EISH', 'BOKKE', 'SHARP', 'BILTONG', 'JOL', 'VUVUZELA']
WEEK_WORD = WORDS[((DT - datetime.date(2026, 11, 30)).days // 7) % len(WORDS)]   # week of 30 Nov 2026 = LEKKER
def spelled(word, letters):
    # how many letters of the word appear in order among this week's one-letter bricks
    k = 0
    for ch in letters:
        if k < len(word) and ch.upper() == word[k]: k += 1
    return k
# special days the owner asked for: date -> theme (beats everything except a milestone)
FEATURE = {'2026-12-02': 'photo', '2026-12-03': 'elf'}
# Carel (4 Dec): this weekend's videos should focus on how the real 2D wall in the app looks.
# With "wall" in stats.json (every brick, oldest first: [color, finish, message, day offset from today, country]),
# these dates draw the app's own 2D wall and build the video around it. DB_WALL2D=1 forces it on any day.
# Carel (5 Dec): keep the real 2D wall for the rest of the week too (the evening run adds "video": "app" on Sun 6, Tue 8 and Fri 11)
WALL2D_DAYS = {f'2026-12-{d:02d}' for d in range(5, 13)}   # Sat 5 to Sat 12 Dec 2026
WALL = s.get('wall') or []
WALL2D = bool(WALL)   # Carel (7 Dec): every day is built on the real 2D wall now (the date list above ended on 12 Dec)
def _off(b): return int(b[3]) if len(b) > 3 and b[3] is not None else 0
if WALL2D and WD == 6 and not s.get('week'):
    s['week'] = [[(DT + datetime.timedelta(days=o)).strftime('%A'), [b[0] for b in WALL if _off(b) == o]] for o in range(-6, 1)]
# words people commented under a video, that are now on the wall: adkit/comments.json, a list of
# {"word": "Lekker", "by": "@thabo" (optional, shown on screen only), "added": "2026-12-22"}; entries from the last 4 days count
def _clean(x, n): return ''.join(ch for ch in str(x or '') if ch.isalnum() or ch in ' @_.-!?\'').strip()[:n]
BUILT = []
try: _cm = json.load(open(os.path.join(KIT, 'comments.json')))
except (OSError, ValueError): _cm = []
for _e in s.get('commented') or _cm:
    try: _age = (DT - datetime.date.fromisoformat(_e.get('added', s.get('date')))).days
    except (TypeError, ValueError): continue
    _w = _clean(_e.get('word'), 12)
    if not (0 <= _age <= 4) or not _w or _w.lower() in {'kfc', 'windows 7', 'bra'}: continue
    _ix = [i for i, b in enumerate(WALL) if isinstance(b[2], str) and b[2].strip().lower() == _w.lower()]
    if _ix and _ix[-1] not in [b[0] for b in BUILT]: BUILT.append((_ix[-1], WALL[_ix[-1]][2].strip(), _clean(_e.get('by'), 18)))
BUILT = BUILT[-2:]
# bricks a day over the last week, for "at this pace it lands in about N days"
RATE = max(1, sum(1 for b in WALL if -7 <= (int(b[3]) if len(b) > 3 and b[3] is not None else 0) <= -1) / 7) if WALL else max(1, s.get('today', 5))
ETA = max(1, math.ceil(left / RATE))
if s.get('video') == 'app': theme = 'app'          # Carel (4 Dec): weekend evening video about the app itself
elif s.get('funny'): theme = 'funny'                 # once, when a big milestone is reached
elif FEATURE.get(DT.isoformat()): theme = FEATURE[DT.isoformat()]
elif s.get('versus') and s['versus'].get('ended'): theme = 'versus'   # a business challenge's result, on any day
elif s.get('versus') and WD in (1, 2, 4): theme = 'versus'   # Carel (18 Dec): a business challenge with real businesses is on
elif left <= 60: theme = 'race'
elif WALL:
    # Carel (21 Dec): three weeks of videos brought almost no sign-ups, so every video now asks viewers to DO something.
    # Mon + Thu: "comment one word, we'll put it on the wall"; Wed + Sat: "you commented, we built it" (words from
    # adkit/comments.json that are really on the wall); Tue + Fri: the race to the next prize brick; Sun: a mystery brick
    # (the best-watched video so far). The weekly secret word and the explainer videos are retired.
    theme = {0: 'comment', 1: 'race', 2: 'built', 3: 'comment', 4: 'race', 5: 'built', 6: 'mystery'}[WD]
    if theme == 'built' and not BUILT: theme = 'hunt' if WD == 5 else 'mystery'
    if theme == 'race' and left > 400: theme = 'mystery'
else: theme = ['wall', 'invite', 'streak', 'towers', 'race'][day % 5]
if theme == 'towers' and not s.get('towers_free'): theme = 'invite' if WALL else 'wall'
if os.environ.get('DB_THEME'): theme = os.environ['DB_THEME']   # force a theme (for testing a new one)
CURIO = ('mystery', 'hunt', 'zoomout')
if theme in CURIO: WALL2D = True   # the curiosity videos are built on the real wall
# words for the curiosity videos: short, curious, harmless words that builders really wrote (no names).
# stats.json may name one ("mystery": "...", "hunt": "...", "zoomout": "..."); otherwise the kit picks one from this list.
SAFE_WORDS = ['Titler', 'Salty', 'Cats', 'Idk', 'Gif', 'Its Finished', 'HO HO HO', 'Happy though',
              'Cacoa', 'UNC', 'Sad', 'Wisdom', 'Freedom']
# Carel (7 Dec): never feature these, even when stats.json names one
NEVER_WORDS = {'kfc', 'windows 7', 'spring oor', 'die wal', 'spring oor die wal', 'bra'}
def pick_word(key, shift):
    want = s.get(key)
    order = ([want] if isinstance(want, str) else []) + SAFE_WORDS[shift % len(SAFE_WORDS):] + SAFE_WORDS[:shift % len(SAFE_WORDS)]
    for wd in order:
        if wd.strip().lower() in NEVER_WORDS: continue
        idx = [i for i, b in enumerate(WALL) if isinstance(b[2], str) and b[2].strip().lower() == wd.strip().lower()]
        if idx: return idx[-1], WALL[idx[-1]][2].strip()
    return len(WALL) - 1, (WALL[-1][2] or '').strip()
def hexrgb(h):
    h = (h or '#d9973a').lstrip('#'); return tuple(int(h[k:k + 2], 16) for k in (0, 2, 4))
def colour_name(h):
    ref = {'red': (200, 45, 55), 'pink': (207, 133, 133), 'orange': (217, 113, 78), 'golden': (217, 151, 58), 'yellow': (248, 216, 8), 'sandy': (212, 167, 106),
           'brown': (160, 98, 58), 'green': (60, 130, 80), 'teal': (95, 163, 176), 'grey-blue': (85, 110, 124), 'navy blue': (8, 8, 136), 'white': (238, 241, 244)}
    c = hexrgb(h); return min(ref, key=lambda n: sum((a - b) ** 2 for a, b in zip(ref[n], c)))
_k0 = (DT - datetime.date(2026, 12, 7)).days
if theme in CURIO:
    CI, CW = pick_word(theme, {'mystery': 0, 'hunt': 7, 'zoomout': 13}[theme] + _k0 * 3)
    CDAY = (DT + datetime.timedelta(days=_off(WALL[CI]))).strftime('%A'); CCOL = colour_name(WALL[CI][0])
if theme in ('comment', 'built') and WALL: WALL2D = True
if theme == 'comment': CI = len(WALL) - 1
if theme == 'app' and WALL: WALL2D = True   # the app video stands in front of the real wall
# each line: (spoken words, scene)
APP_WORD = ['HOWZIT', 'LEKKER', 'SHARP', 'YEBO'][day % 4]
if theme == 'app':
    LINES = [("Here's how Daily Brick works.", ('phone', 'home', 'HOW IT', 'WORKS')),
             ("Every day, you get one free brick.", ('phone', 'open', '1 FREE BRICK', 'EVERY DAY')),
             ("Pick a colour, and write a word on it.", ('phone', 'pick', 'PICK A COLOUR', '+ WRITE A WORD')),
             ("Tap place, and it lands on the wall. Keep your streak for free rewards!", ('phone', 'place', 'TAP', 'PLACE!')),
             ("Invite a friend, and you both get a free Gold brick!", ('phone', 'invite', 'INVITE A FRIEND', '= 2 GOLD BRICKS')),
             ("It's free. Place your first brick today!", ('cta', 'PLACE YOUR', 'FIRST BRICK'))]
elif theme == 'race':
    LINES = [(f"Someone is about to win brick number {nxt}." if left <= 60 else f"The race to brick number {nxt} is on!", ('breaking',)),
             (f"Only {left} bricks to go until brick number {nxt}!" if left <= 60 else f"{left} bricks to go. At this pace, that's about {ETA} days.", ('progress', total, nxt)),
             ("Whoever places it wins a free Gold brick, and a month of Supporter.", ('prize', nxt)),
             ("Will it be you? Place yours now!", ('cta', 'WILL IT BE', 'YOU?'))]
elif theme == 'wall':
    LINES = [(f"{s['today']} strangers wrote on this wall today." if s['today'] >= 5 else f"{total} strangers' words, on one wall.", ('headline', 'WRITTEN BY', 'STRANGERS')),
             (f"The wall now has {total} bricks, from {s['users']} builders.", ('counter', total, f"bricks from {s['users']} builders")),
             (f"Today alone, {s['today']} new bricks went up.", ('counter', s['today'], 'new bricks today!')) if s['today'] >= 10 else
             (f"Our best builder is on a {s['best_streak']}-day streak!", ('streak', s['best_streak'])),
             ("Your free brick for today is still waiting.", ('brick', 'YOURS?', CORAL)),
             ("Tap the link and add yours!", ('cta', 'ADD YOUR', 'BRICK'))]
elif theme == 'invite':
    LINES = [("Want a free Gold brick?", ('brick', 'GOLD', GOLD)),
             ("Invite a friend to Daily Brick.", ('pill', 'Share your link on', 'WhatsApp')),
             ("When they place their first brick, you both get one!", ('two',)),
             ("Up to twenty friends. Start sharing today!", ('cta', 'SHARE YOUR', 'LINK'))]
elif theme == 'funny':
    fw = s['funny'][:10]   # ordered from number 10 to number 1
    LINES = [(f"We just hit {s.get('milestone', 500)} bricks!", ('headline', f"{s.get('milestone', 500):,}", 'BRICKS!')),
             ("Here are the ten funniest words people wrote on the wall, from number ten down to number six.", ('countdown', fw[:5], 10)),
             ("Getting funnier! Here are numbers five, four, three, and two.", ('countdown', fw[5:9], 5)),
             ("And the funniest word on the whole wall, number one, is...", ('reveal', fw[9], 99)),
             (f"{fw[9]}! A true classic.", ('reveal', fw[9], 0)),
             ("What will you write? Add your brick!", ('cta', 'WHAT WILL', 'YOU WRITE?'))]
elif theme == 'versus':
    # Carel (18 Dec): business challenge. stats.json "versus": {"a", "b", "score_a", "score_b", "people_a", "people_b",
    # "days_left", "prize", "slug_a", "slug_b", "ended"}; a side gets a point for each day one of its people places a brick
    VS = s['versus']; VA, VB = VS['a'], VS['b']; SA, SB = int(VS.get('score_a') or 0), int(VS.get('score_b') or 0)
    VDL = int(VS.get('days_left') or 0); VLEAD = VA if SA > SB else VB
    if VS.get('ended'):
        LINES = [(f"{VA} versus {VB}. The challenge is over!", ('versus', VA, VB, SA, SB, False)),
                 (f"Final score: {VA} {SA}, {VB} {SB}." if SA != SB else f"Final score: {SA} each. It's a draw!", ('versus', VA, VB, SA, SB, True)),
                 (f"Congratulations, {VLEAD}!" if SA != SB else "What a battle!", ('headline', 'WINNER:' if SA != SB else "IT'S A", VLEAD.upper() if SA != SB else 'DRAW!')),
                 ("Want your business in the next challenge?", ('cta', 'YOUR BUSINESS', 'NEXT?'))]
    else:
        LINES = [(f"{VA} versus {VB}. Who builds more?", ('versus', VA, VB, SA, SB, False)),
                 (("It's neck and neck!" if SA == SB else f"{VLEAD} is in the lead!") + f" {VA} {SA}, {VB} {SB}.", ('versus', VA, VB, SA, SB, True)),
                 ("Every day you place a brick for your team, they get a point.", ('headline', '1 BRICK A DAY', '= 1 POINT')),
                 (("Last day!" if VDL <= 1 else f"{VDL} days left.") + " Pick a side, and place your brick!", ('cta', 'PICK A', 'SIDE!'))]
elif theme == 'challenge':
    LINES = [(f"Can {s['users']} strangers spell one secret word, one brick at a time?", ('headline', 'SECRET WORD', 'CHALLENGE')),
             (f"This week's secret word is {WEEK_WORD.capitalize()}.", ('letters', WEEK_WORD, None)),
             ("Write just one letter of it on your brick.", ('brick', WEEK_WORD[0], CORAL)),
             ("Can we spell it in order by Saturday?", ('letters', WEEK_WORD, 0)),
             ("Grab a letter and place your brick!", ('cta', 'GRAB A', 'LETTER!'))]
elif theme == 'challenge_result':
    got = spelled(WEEK_WORD, s.get('letters', [])); done = got >= len(WEEK_WORD)
    LINES = [(f"{s['users']} strangers tried to spell one secret word. Did they do it?", ('headline', 'DID THEY', 'DO IT?')),
             (f"The word was {WEEK_WORD.capitalize()}.", ('letters', WEEK_WORD, None)),
             (("You did it! The wall spelled it in order!" if done else f"We got {got} of the {len(WEEK_WORD)} letters in order!"), ('letters', WEEK_WORD, got)),
             ("A new secret word drops on Monday.", ('headline', 'NEW WORD', 'ON MONDAY')),
             ("Keep building, and see you on the wall!", ('cta', 'KEEP', 'BUILDING!'))]
elif theme == 'timelapse':
    wk = s['week']; wk_total = sum(len(d[1]) for d in wk)
    LINES = [("Here's how the wall grew this week!", ('timelapse', wk, 0.0)),
             (f"{wk_total} new bricks in just seven days.", ('timelapse', wk, 1.0)),
             ("Thank you to every single builder!", ('headline', 'THANK YOU', 'BUILDERS!')),
             ("Next week, add yours too!", ('cta', 'ADD YOURS', 'NEXT WEEK'))]
elif theme == 'photo':
    LINES = [("Did you know your brick can carry a picture?", ('headline', 'YOUR PHOTO', 'ON THE WALL')),
             ("Add a photo to today's brick for just nineteen rand.", ('photobrick', 0)),
             ("Your pet, your family, your holiday, anything you love.", ('photowall',)),
             ("It stays up on the wall for everyone to see.", ('photobrick', 1)),
             ("Put your picture on the wall today!", ('cta', 'ADD YOUR', 'PHOTO!'))]
elif theme == 'elf':
    LINES = [("There's an elf hiding on our wall!", ('headline', 'AN ELF IS', 'HIDING!')),
             ("Every day, he hides behind a different brick.", ('elfwall', .2)),
             ("Spot the tip of his red hat, and tap him before anyone else.", ('elfwall', 1)),
             ("The first one to catch him wins a legendary Elf brick!", ('elfbrick',)),
             ("Can you find him today?", ('cta', 'CAN YOU', 'FIND HIM?'))]
elif theme == 'streak':
    LINES = [(f"Our best builder has a {s['best_streak']}-day streak!", ('streak', s['best_streak'])),
             ("One brick a day, every day, and the rewards keep coming.", ('rewards',)),
             ("Seven days gets you a Glazed brick, and thirty days a Gold one.", ('headline', '7 days = GLAZED', '30 days = GOLD')),
             ("Start your streak today. It's free!", ('cta', 'START YOUR', 'STREAK'))]
elif theme == 'mystery':
    LINES = [(f"Someone wrote this on brick number {CI + 1}.", ('focus', CI, None, f'BRICK #{CI + 1}', 'WHAT DOES IT SAY?')),
             (f"{CW}. And we still have no idea why.", ('focus', CI, CW, f'BRICK #{CI + 1}', 'NO IDEA WHY')),
             (f"It's one of {total} bricks, each one written by a stranger, one a day.", ('pullback', CI, f'{total:,} BRICKS', 'ALL STRANGERS')),
             ("Some are names. Some are jokes. Some are secrets.", ('drift',)),
             ("What would you write?", ('cta', 'WHAT WOULD', 'YOU WRITE?'))]
elif theme == 'hunt':
    LINES = [(f"Somewhere on this wall, someone wrote {CW}.", ('search', CI, 0, CW)),
             (f"It's hiding among {total} bricks.", ('search', CI, 1, CW)),
             (f"Here's a clue. It's a {CCOL} brick, and it went up on a {CDAY}.", ('clue', CI, CW)),
             ("Can you find it? Open the wall and look!", ('cta', 'CAN YOU', 'FIND IT?'))]
elif theme == 'comment':
    LINES = [("Comment one word. We'll put it on this wall.", ('focus', CI, None, 'COMMENT', 'ONE WORD')),
             ("The best words go up on real bricks, and we'll show you where.", ('pullback', CI, 'YOUR WORD', 'ON THE WALL')),
             (f"{total} bricks so far, and every one was written by a real person.", ('drift',)),
             ("Drop your word in the comments, or place your own brick for free.", ('cta', 'COMMENT', 'YOUR WORD'))]
elif theme == 'built':
    (i0, w0, b0) = BUILT[0]
    LINES = [("You commented. We built it.", ('focus', i0, None, 'YOU COMMENTED', 'WE BUILT IT')),
             (f"{w0}. Now on brick number {i0 + 1}, for everyone to see.", ('focus', i0, w0, f'BRICK #{i0 + 1}', b0.upper() if b0 else 'FROM THE COMMENTS'))]
    if len(BUILT) > 1:
        (i1, w1, b1) = BUILT[1]
        LINES.append((f"And {w1}, on brick number {i1 + 1}.", ('focus', i1, w1, f'BRICK #{i1 + 1}', b1.upper() if b1 else 'FROM THE COMMENTS')))
    LINES.append(("Want yours next? Comment one word, or place your own brick for free.", ('cta', 'YOUR WORD', 'NEXT?')))
elif theme == 'zoomout':
    LINES = [("This is one brick.", ('focus', CI, CW, 'THIS IS', 'ONE BRICK')),
             ("One person. One word. One day.", ('focus', CI, CW, 'ONE PERSON', 'ONE WORD')),
             (f"Now watch what happens when {s['users']} strangers do it every day.", ('pullback', CI, f"{s['users']} STRANGERS", 'EVERY DAY')),
             (f"{total} bricks, and counting.", ('drift',)),
             ("So, where's your brick?", ('cta', "WHERE'S", 'YOUR BRICK?'))]
else:
    LINES = [("Own a business?", ('headline', 'OWN A', 'BUSINESS?')),
             ("Every seventy bricks, a new tower goes up on the wall.", ('counter', s['towers_built'], 'towers on the wall')),
             ("Put your logo on one for just ninety-nine rand for thirty days.", ('pill', 'Your logo on a tower', 'R99 / 30 days')),
             ("Tap the link and claim your tower!", ('cta', 'CLAIM YOUR', 'TOWER'))]

if WALL2D and theme not in ('app', 'comment', 'built') + CURIO:
    WK_IDX = [i for i, b in enumerate(WALL) if _off(b) > -7]
    if theme == 'timelapse':
        LINES = [(f"{len(WK_IDX)} bricks. Seven days. Watch this.", ('realtl', 0.0)),
                 ("Every one of them was placed by hand, one a day.", ('realtl', 1.0)),
                 ("Look at all the colours and words you added!", ('wallzoom',)),
                 ("Thank you to every single builder!", ('headline', 'THANK YOU', 'BUILDERS!')),
                 ("Next week, add yours too!", ('cta', 'ADD YOURS', 'NEXT WEEK'))]
    else:
        # Carel (8 Dec): the theme's own hook comes first; the real-wall tour follows as the second line
        LINES.insert(1, ("This is the real wall, live in the app.", ('walltour',)))
        if theme == 'challenge_result':
            LETTER_IDX = [i for i, b in enumerate(WALL) if _off(b) >= -WD and isinstance(b[2], str) and len(b[2].strip()) == 1 and b[2].strip().isalpha()]
            if LETTER_IDX: LINES.insert(4, ("Here are this week's letter bricks, right on the wall.", ('wallfind', LETTER_IDX)))

# ---------------- voice ----------------
from piper import PiperVoice, SynthesisConfig
voice = PiperVoice.load(VOICE, config_path=VOICE + '.json')
durs = []
for i, (txt, _) in enumerate(LINES):
    fn = os.path.join(OUT, f'vo_{i}.wav')
    with wave.open(fn, 'wb') as w: voice.synthesize_wav(txt, w, syn_config=SynthesisConfig(length_scale=0.92, noise_scale=0.62, noise_w_scale=0.75))
    durs.append(float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', fn])))
S = []; t = 0.0
# Carel (8 Dec): views fell, so the voice and text start in the very first frame (was 0.5 s of nothing)
for i, d in enumerate(durs): t += 0.05 if i == 0 else 0.4; S.append(round(t, 3)); t += d
TOTAL = round(t + 2.6, 2)
json.dump({'starts': S, 'durs': durs, 'texts': [l[0] for l in LINES], 'total': TOTAL, 'theme': theme}, open(os.path.join(OUT, 'timeline.json'), 'w'))
subprocess.check_call([sys.executable, os.path.join(KIT, 'music.py'), OUT, str(TOTAL)])

# ---------------- Brix: 3D presenter, lip-synced ----------------
SR = 22050; NF = int(TOTAL * FPS) + 2; vo = np.zeros(int(TOTAL * SR) + SR)
for i, st in enumerate(S):
    raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', os.path.join(OUT, f'vo_{i}.wav'), '-f', 's16le', '-ac', '1', '-ar', str(SR), '-'])
    x = np.frombuffer(raw, np.int16) / 32768.0; j = int(st * SR); vo[j:j + len(x)] += x
hop = SR // FPS
rms = np.array([np.sqrt(np.mean(vo[k * hop:(k + 1) * hop] ** 2) + 1e-12) for k in range(NF)])
rms /= max(1e-6, np.percentile(rms[rms > 0.01], 95))
MOUTH = np.convolve(np.clip((rms - .08) / .75, 0, 1) ** .8, [.25, .5, .25], 'same')
rng = random.Random(day); BL = []; tb = 1.4
while tb < TOTAL: BL.append(tb); tb += rng.uniform(2.2, 3.6)
def line_at(t):
    k = -1
    for i, st in enumerate(S):
        if t >= st - .2: k = i
    return k
def brix_params(t):
    f = min(NF - 1, int(t * FPS)); m = float(MOUTH[f]); k = line_at(t)
    pose = 'wave' if k <= 0 or t > S[-1] + durs[-1] - 0.1 else ('open' if k % 2 == 0 else 'idle')
    if LINES[max(k, 0)][1][0] in ('prize', 'brick') and k > 0: pose = 'up'
    blink = max([0] + [1 - abs(t - b) / .07 for b in BL if abs(t - b) < .07])
    return dict(mouth=m, blink=blink, brow=(0.6 if pose == 'open' else 0.2) + min(1, max(0, (m - .7) * 3)) * .5, pose=pose,
                wave=(math.sin(t * 9) - 1) / 2, tilt=3 * math.sin(t * 1.3) + 2 * m * math.sin(t * 7), turn=.06 * math.sin(t * .55), nod=.03 * m, bob=.02 * math.sin(t * 2.1))
BRIX = os.path.join(OUT, 'brix'); os.makedirs(BRIX, exist_ok=True)
def serve():
    sock = socket.socket(); sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]; sock.close()
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=KIT)
    h.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', port), h); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return port
async def film_brix(port):
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        exe = '/usr/bin/google-chrome' if os.path.exists('/usr/bin/google-chrome') else None
        br = await p.chromium.launch(executable_path=exe, args=['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
        pg = await br.new_page(viewport={'width': 1000, 'height': 1150})
        await pg.goto(f'http://127.0.0.1:{port}/brix.html'); await pg.wait_for_timeout(1500)
        for f in range(int(TOTAL * FPS) + 1):
            await pg.evaluate('p => window.pose(p)', brix_params(f / FPS))
            await pg.screenshot(path=os.path.join(BRIX, f'f{f:04d}.png'), omit_background=True)
        await br.close()
TEST = os.environ.get('DB_TEST_FRAMES')   # e.g. '1,4,8': draw a few frames and stop (for checking a new theme)
if not TEST and SHOW_BRIX: asyncio.run(film_brix(serve()))

# ---------------- background footage ----------------
CLIPS = []
for c in ('1_Wall_Aerial', '2_Wall_Flyalong', '3_Wall_PullBack'):
    d = os.path.join(OUT, 'bg_' + c); os.makedirs(d, exist_ok=True)
    if not os.listdir(d): subprocess.check_call(['ffmpeg', '-v', 'error', '-i', os.path.join(KIT, 'clips', c + '.mp4'), '-vf', f'scale={W}:{H}', '-q:v', '4', os.path.join(d, 'f%04d.jpg')])
    CLIPS.append((d, len(os.listdir(d))))
# ---------------- the real 2D wall (weekend focus) ----------------
if WALL2D:
    import wall2d
    WINFO = wall2d.capture(WALL, total, DT.isoformat(), os.path.join(OUT, 'wall2d.png'))
    _w = Image.open(os.path.join(OUT, 'wall2d.png')).convert('RGB'); WW, WH = _w.size; PAD = 1000; WBG = (7, 24, 32)
    WIMG = Image.new('RGB', (WW + 2 * PAD, WH + 2 * PAD), WBG); WIMG.paste(_w, (PAD, PAD)); del _w
    WRECT = WINFO['rects']; NB = len(WRECT)
    _nx = WRECT[-1]; NEWEST = (_nx[0] + _nx[2] / 2, _nx[1] + _nx[3] / 2)
    ZFIT = W / WW   # the whole width of the wall
def wall_view(cx, cy, z, dark=0.0):
    bw, bh = W / z, H / z
    x0 = min(max(cx - bw / 2, -PAD), WW + PAD - bw); y0 = min(max(cy - bh / 2, -PAD), WH + PAD - bh)
    im = WIMG.resize((W, H), Image.BILINEAR, box=(x0 + PAD, y0 + PAD, x0 + PAD + bw, y0 + PAD + bh)).convert('RGBA')
    if dark: im.alpha_composite(Image.new('RGBA', (W, H), NAVY + (int(255 * dark),)))
    return im, (x0, y0, z)
def to_frame(r, view):
    x0, y0, z = view; return ((r[0] - x0) * z, (r[1] - y0) * z, (r[0] + r[2] - x0) * z, (r[1] + r[3] - y0) * z)
def lerp(a, b, u): return a + (b - a) * u
def smooth(u): u = clamp(u); return u * u * (3 - 2 * u)
TOP_Y = 420   # where the top of the wall sits in the time-lapse
def wall_shot(k, spec, lt):
    kind = spec[0]; d = durs[k] + .4; u = smooth(lt / d)
    top = (H / 2) / ZFIT   # camera centre that puts the top of the wall at the top of the frame, whole width
    if kind == 'walltour':
        return lerp(NEWEST[0], WW / 2, u), lerp(NEWEST[1] + 60, top - 40, u), lerp(1.35, ZFIT, u), 0.0
    if kind == 'drift':   # a slow pan across the middle of the wall
        return lerp(WW * .3, WW * .7, u), WH * .5 + lerp(-150, 150, u), .95, .1
    if kind == 'wallzoom':
        return lerp(420, WW - 420, u), lerp(260, 900, u), 1.05, 0.0
    if kind == 'realtl':
        # follow the top of the growing wall, close enough to read the bricks
        z = .74; base, shown, last = tl_state(spec, lt); ry = WRECT[last][1] if last >= 0 else WH
        return WW / 2, ry + (H / 2 - TOP_Y) / z, z, 0.0
    if kind == 'wallfind':
        # glide from letter to letter, oldest first
        cs = [(WRECT[i][0] + WRECT[i][2] / 2, WRECT[i][1] + WRECT[i][3] / 2) for i in sorted(spec[1])]
        q = smooth(lt / d) * (len(cs) - 1); j = min(len(cs) - 2, int(q)) if len(cs) > 1 else 0; f = q - j if len(cs) > 1 else 0
        a, b = cs[j], cs[min(j + 1, len(cs) - 1)]
        return lerp(a[0], b[0], f), lerp(a[1], b[1], f) + 120, 0.95, 0.1
    if kind in ('focus', 'pullback', 'search', 'clue'):
        r = WRECT[spec[1]]; bx, by = r[0] + r[2] / 2, r[1] + r[3] / 2
        if kind == 'focus':   # close on the brick, with room above it for the big words
            z = 2.5 + .25 * u if spec[2] is None else 2.75 + .15 * u
            return bx, by - 160 / z, z, .25
        if kind == 'pullback':   # from the brick out to the whole wall
            z = math.exp(lerp(math.log(2.9), math.log(ZFIT), u)); f = smooth(clamp(lt / d * 1.3))
            return lerp(bx, WW / 2, f), lerp(by - 160 / z, WH / 2, f), z, lerp(.25, .2, u)
        if kind == 'search':     # drift over the wall, away from the answer
            far = 1 if bx < WW / 2 else 0; x0, x1 = (WW * .78, WW * .22) if far else (WW * .22, WW * .78)
            y = WH * (.18 if spec[2] == 0 else .55)
            if abs(y - by) < 500: y = (by + 900) if by + 900 < WH else (by - 900)
            return lerp(x0, x1, u), y, .9, .15
        if kind == 'clue':       # the neighbourhood of the answer, without pointing at it
            ox, oy = 330 * (1 if bx < WW / 2 else -1), 240 * (1 if by < WH / 2 else -1)
            return bx + ox, by + oy, lerp(.62, .7, u), .12
    if kind == 'cta':
        return WW / 2, lerp(top, top + 500, u), ZFIT * 1.05, .45
    ph = (k * 0.37) % 1; z = 1.0
    return WW / 2 + 260 * math.sin(k * 2.1), lerp(WH * (.08 + .5 * ph), WH * (.08 + .5 * ph) + 220, u), z, .38
def tl_state(spec, lt):
    span = sum(durs[:2]) + .4; start = spec[1]
    prog = clamp((start * durs[0] + max(0, lt) + (0 if start == 0 else .4)) / span)
    base = WK_IDX[0] if WK_IDX else NB; shown = int(round((NB - base) * prog)); return base, shown, base + shown - 1
def real_scene(img, spec, t, t0, lt, view):
    kind = spec[0]
    if kind == 'realtl':
        base, shown, last = tl_state(spec, lt)
        d = ImageDraw.Draw(img)
        if shown < NB - base:
            ry = WRECT[last][1] if last >= 0 else WH
            _, fy, _, _ = to_frame([0, ry - 4, 1, 1], view)
            if fy > 0: d.rectangle([0, 0, W, fy], fill=WBG)
            for j in range(last + 1, NB):
                if WRECT[j][1] >= ry - 4: d.rectangle(to_frame([WRECT[j][0] - 4, WRECT[j][1] - 4, WRECT[j][2] + 8, WRECT[j][3] + 8], view), fill=WBG)
        day = (DT + datetime.timedelta(days=_off(WALL[max(base, last)]))).strftime('%A') if WALL else ''
        put(img, pill(day.upper(), 60, INK, GOLD, 50, 112), W / 2, 130, 1)
        put(img, pill(f'+{shown} bricks', 52, INK, MINT, 50, 100), W / 2, 245, 1)
    elif kind == 'walltour' and lt > 1.0:
        put(img, pill(f'{total:,} bricks  ·  {s["users"]} builders', 50, INK, MINT, 50, 104), W / 2, 1640, ease_out_back((lt - 1.0) / .3))
    elif kind == 'wallfind':
        d = ImageDraw.Draw(img, 'RGBA'); a = .6 + .4 * math.sin(t * 6)
        for n, i in enumerate(spec[1]):
            if lt < .25 * n: continue
            x0, y0, x1, y1 = to_frame(WRECT[i], view)
            for w, al in ((18, .25), (9, .6), (5, 1)): d.rounded_rectangle([x0 - w, y0 - w, x1 + w, y1 + w], 10 + w, outline=GOLD + (int(255 * al * a),), width=5)
    elif kind in ('focus', 'pullback'):
        i = spec[1]; x0, y0, x1, y1 = to_frame(WRECT[i], view); col = hexrgb(WALL[i][0]); d = ImageDraw.Draw(img, 'RGBA')
        if kind == 'focus':
            # a crisp copy of the real brick on top of the wall picture: its word hidden ("?") or shown
            lab = spec[2] if spec[2] else '?'; bw, bh = int(x1 - x0), int(y1 - y0)
            dark = sum(col) < 300
            b = brick_sprite(bw, bh, col, 'plain', seed=i, label=lab, lsize=fit_lab(lab, int(bh * .5), bw * .82))
            k = ease_out_back(clamp(lt / .3)) if spec[2] and k_first(spec) else 1
            put(img, b, (x0 + x1) / 2, (y0 + y1) / 2, k)
            a = .6 + .4 * math.sin(t * 5)
            for w, al in ((26, .25), (14, .6), (7, 1)): d.rounded_rectangle([x0 - w, y0 - w, x1 + w, y1 + w], 14 + w, outline=GOLD + (int(255 * al * a),), width=6)
        else:
            w = max(6, 22 * (1 - smooth(lt / 1.2)))
            if w > 6.5: d.rounded_rectangle([x0 - w, y0 - w, x1 + w, y1 + w], 12, outline=GOLD + (230,), width=6)
        a1, a2 = (spec[3], spec[4]) if kind == 'focus' else (spec[2], spec[3])
        slam(img, a1, fit(a1, 120), CREAM, 330, t, t0); slam(img, a2, fit(a2, 110), GOLD, 480, t, t0 + .35)
    elif kind == 'search':
        slam(img, 'FIND THIS WORD' if spec[2] == 0 else 'HIDING AMONG', fit('FIND THIS WORD', 100), CREAM, 300, t, t0)
        if spec[2] == 0: put(img, pill(f'“{spec[3]}”', fit(spec[3], 110, 820), INK, GOLD, 70, 200), W / 2, 480, ease_out_back((lt - .35) / .3))
        else: slam(img, f'{total:,} BRICKS', fit(f'{total:,} BRICKS', 130), GOLD, 460, t, t0 + .35)
        # a magnifying glass sweeping the wall
        mx, my = W / 2 + 330 * math.sin(t * 1.7), 1080 + 180 * math.sin(t * 2.3); d = ImageDraw.Draw(img, 'RGBA')
        d.ellipse([mx - 120, my - 120, mx + 120, my + 120], outline=(255, 255, 255, 235), width=14)
        d.line([(mx + 85, my + 85), (mx + 200, my + 200)], fill=(255, 255, 255, 235), width=26)
    elif kind == 'clue':
        slam(img, 'CLUE', 130, CREAM, 300, t, t0)
        if lt > .5: put(img, pill(f'a {CCOL} brick', 70, INK, MINT, 60, 140), W / 2, 470, ease_out_back((lt - .5) / .3))
        if lt > 1.4: put(img, pill(f'placed on a {CDAY}', 70, INK, GOLD, 60, 140), W / 2, 640, ease_out_back((lt - 1.4) / .3))
        # a big pulsing circle over the area where it hides
        x0, y0, x1, y1 = to_frame(WRECT[spec[1]], view); cx, cy = (x0 + x1) / 2 + 40 * math.sin(spec[1]), (y0 + y1) / 2 + 30 * math.cos(spec[1])
        r = 330 + 18 * math.sin(t * 5); d = ImageDraw.Draw(img, 'RGBA')
        for a in range(0, 360, 12): d.arc([cx - r, cy - r, cx + r, cy + r], a, a + 7, fill=GOLD + (230,), width=10)
def k_first(spec):
    # the reveal pops only on the first line that shows the word
    for _, sp in LINES:
        if sp[0] == 'focus' and sp[2]: return sp is spec
    return False
REAL_KINDS = ('walltour', 'wallzoom', 'wallfind', 'realtl', 'drift', 'focus', 'pullback', 'search', 'clue')
# ---------------- the app on a phone (weekend evening video) ----------------
if theme == 'app':
    import appfilm
    APP = appfilm.film(WALL, total, DT.isoformat(), os.path.join(OUT, 'app'), APP_WORD)
    PH_H = 1290; PH_W = int(PH_H * APP['size'][0] / APP['size'][1]); PH_TOP = 350; BZ = 18
    _pm = Image.new('L', (PH_W, PH_H)); ImageDraw.Draw(_pm).rounded_rectangle([0, 0, PH_W - 1, PH_H - 1], 54, fill=255)
    PHONE = Image.new('RGBA', (PH_W + 2 * BZ, PH_H + 2 * BZ)); _d = ImageDraw.Draw(PHONE)
    _d.rounded_rectangle([0, 0, PHONE.width - 1, PHONE.height - 1], 72, fill=(16, 18, 22, 255), outline=(90, 96, 104, 255), width=4)
    _shot = {}
    def phone_screen(path):
        if path not in _shot:
            if len(_shot) > 6: _shot.clear()
            im = Image.open(path).convert('RGBA').resize((PH_W, PH_H), Image.LANCZOS); im.putalpha(_pm); _shot[path] = im
        return _shot[path]
def line_len(k): return (S[k + 1] if k + 1 < len(S) else TOTAL) - S[k]
def phone_scene(img, k, spec, t, t0, lt):
    seg = spec[1]; fr = APP['segments'][seg]; T = max(.1, fr[-1][0]); cur = clamp(lt / max(.5, line_len(k) - .1)) * T
    path = fr[0][1]
    for ft, fp in fr:
        if ft <= cur: path = fp
        else: break
    x0 = W // 2 - PHONE.width // 2; y0 = PH_TOP - BZ; sc = ease_out_back(clamp(lt / .35)) if k == 0 else 1
    ph = PHONE.copy(); ph.alpha_composite(phone_screen(path), (BZ, BZ))
    d = ImageDraw.Draw(ph, 'RGBA')
    for tt, fx, fy in APP['taps'].get(seg, []):
        a = cur - tt
        if -0.35 < a < 0.7:
            cx, cy = BZ + fx * PH_W, BZ + fy * PH_H
            if a < 0: r = 34; d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, int(150 * (1 + a / .35))))
            else: r = 34 + 90 * a / .7; d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 255, 255, int(230 * (1 - a / .7))), width=8)
    put(img, ph, W / 2, y0 + ph.height / 2, sc)
    slam(img, spec[2], fit(spec[2], 80, 620), CREAM, 150, t, t0); slam(img, spec[3], fit(spec[3], 80, 760), GOLD, 240, t, t0 + .3)
_fc = {}
def film(ci, i, dark=0.3, blur=0):
    d, n = CLIPS[ci % 3]; i = int(i) % (2 * n - 2); i = i if i < n else 2 * n - 2 - i   # play back and forth
    key = (ci, i, dark, blur)
    if key not in _fc:
        if len(_fc) > 4: _fc.clear()
        im = Image.open(os.path.join(d, f'f{i + 1:04d}.jpg')).convert('RGB')
        if blur: im = im.filter(ImageFilter.GaussianBlur(blur))
        im = im.convert('RGBA'); im.alpha_composite(Image.new('RGBA', (W, H), NAVY + (int(255 * dark),))); _fc[key] = im
    return _fc[key].copy()

# ---------------- drawing helpers ----------------
def shade(img, top=True, h=760, a=200):
    sh = Image.new('RGBA', (W, h)); d = ImageDraw.Draw(sh)
    for y in range(h):
        k = (1 - y / h) if top else (y / h); d.line([(0, y), (W, y)], fill=NAVY + (int(a * k ** 1.5),))
    img.alpha_composite(sh, (0, 0 if top else H - h))
def pill(txt, size, fg, bg, padx=50, h=None):
    sp = text_sprite(txt, size, fg, shadow=False); h = h or int(size * 1.9)
    im = Image.new('RGBA', (sp.width + 2 * padx - 60, h)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, im.width - 1, h - 1], h // 2, fill=bg + (255,)); im.alpha_composite(sp, ((im.width - sp.width) // 2, h // 2 - sp.height // 2))
    return im
def slam(img, txt, size, col, cy, t, t0):
    if t >= t0: put(img, text_sprite(txt, size, col), W / 2, cy, 2.0 - ease_out(clamp((t - t0) / .18)), clamp((t - t0) / .06))
def flash(img, t, t0, dur=.15, a=.55):
    if t0 <= t < t0 + dur: img.alpha_composite(Image.new('RGBA', (W, H), (255, 255, 255, int(255 * a * (1 - (t - t0) / dur)))))
def fit(txt, size, maxw=980):
    while size > 40 and text_sprite(txt, size, CREAM).width > maxw: size -= 6
    return size
LOGO = Image.new('RGBA', (360, 260))
for col, cx, cy in ((CORAL, 100, 190), (MINT, 260, 190), (GOLD, 180, 112)):
    b = brick_sprite(150, 66, col, 'plain', seed=3); LOGO.alpha_composite(b, (int(cx - b.width / 2), int(cy - b.height / 2)))
def qrcard(path):
    q = Image.open(path).convert('RGBA').resize((230, 230), Image.LANCZOS)
    c = Image.new('RGBA', (260, 330)); d = ImageDraw.Draw(c); d.rounded_rectangle([0, 0, 259, 329], 24, fill=(255, 255, 255, 255))
    c.alpha_composite(q, (15, 12)); sp = text_sprite('Scan me', 34, INK, shadow=False); c.alpha_composite(sp, ((260 - sp.width) // 2, 252))
    return c
QR = {'main': qrcard(os.path.join(KIT, 'DailyBrick_QR.png')), 'tiktok': qrcard(os.path.join(KIT, 'DailyBrick_QR_TikTok.png'))}
_cap = {}
def caption(img, t, y=850):
    for i, st in enumerate(S[:-1]):
        e = st + durs[i] + .15
        if st <= t < e:
            if i not in _cap:
                sps = [text_sprite(l, 42, CREAM, shadow=False, medium=True) for l in textwrap.wrap(LINES[i][0], 34)]
                w = max(x.width for x in sps) + 30; h = sum(x.height - 20 for x in sps) + 34
                im = Image.new('RGBA', (w, h)); ImageDraw.Draw(im).rounded_rectangle([0, 0, w - 1, h - 1], 24, fill=(0, 0, 0, 160))
                yy = 6
                for x in sps: im.alpha_composite(x, ((w - x.width) // 2, yy - 6)); yy += x.height - 20
                _cap[i] = im
            put(img, _cap[i], W / 2, y, 1, clamp((t - st) / .1) * clamp((e - t) / .12))

def spec_dur(t0):
    return durs[S.index(t0)] if t0 in S else 2.0
def fit_lab(txt, size=90, maxw=560):
    while size > 30 and font(size).getlength(txt) > maxw: size -= 4
    return size
def picture(i, w, h):
    # simple drawn "photos" for the photo-brick theme (no real people's photos)
    im = Image.new('RGB', (w, h)); d = ImageDraw.Draw(im)
    if i == 0:    # sunset over Table Mountain
        for y in range(h): k = y / h; d.line([(0, y), (w, y)], fill=(int(255 - 40 * k), int(150 + 40 * k), int(90 + 60 * k)))
        d.ellipse([w * .58, h * .2, w * .82, h * .2 + w * .24], fill=(255, 230, 140))
        d.polygon([(0, h), (0, h * .62), (w * .18, h * .45), (w * .7, h * .45), (w * .85, h * .58), (w, h * .66), (w, h)], fill=(70, 60, 90))
        d.rectangle([0, h * .82, w, h], fill=(40, 90, 140))
    elif i == 1:  # a dog
        d.rectangle([0, 0, w, h], fill=(150, 210, 235)); d.rectangle([0, h * .75, w, h], fill=(110, 180, 90))
        cx, cy, r = w / 2, h * .55, h * .3
        d.ellipse([cx - r * 1.35, cy - r * .9, cx - r * .55, cy + r * .5], fill=(120, 70, 40)); d.ellipse([cx + r * .55, cy - r * .9, cx + r * 1.35, cy + r * .5], fill=(120, 70, 40))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(205, 150, 90))
        for sx in (-1, 1): d.ellipse([cx + sx * r * .4 - r * .12, cy - r * .3, cx + sx * r * .4 + r * .12, cy - r * .06], fill=(30, 20, 20))
        d.ellipse([cx - r * .45, cy + r * .1, cx + r * .45, cy + r * .75], fill=(245, 225, 200)); d.ellipse([cx - r * .15, cy + r * .12, cx + r * .15, cy + r * .35], fill=(30, 20, 20))
    elif i == 2:  # a heart
        d.rectangle([0, 0, w, h], fill=(255, 205, 215)); cx, cy, r = w / 2, h * .42, h * .2
        d.ellipse([cx - 2 * r, cy - r, cx, cy + r], fill=(226, 40, 70)); d.ellipse([cx, cy - r, cx + 2 * r, cy + r], fill=(226, 40, 70))
        d.polygon([(cx - 1.95 * r, cy + r * .3), (cx + 1.95 * r, cy + r * .3), (cx, cy + 2.4 * r)], fill=(226, 40, 70))
    else:         # a birthday cake
        d.rectangle([0, 0, w, h], fill=(255, 240, 200)); cx = w / 2
        d.rounded_rectangle([cx - w * .28, h * .5, cx + w * .28, h * .85], 10, fill=(240, 140, 170)); d.rectangle([cx - w * .28, h * .5, cx + w * .28, h * .58], fill=(255, 255, 255))
        for k in (-1, 0, 1):
            x = cx + k * w * .14; d.rectangle([x - 5, h * .3, x + 5, h * .5], fill=(95, 214, 196)); d.ellipse([x - 9, h * .18, x + 9, h * .3], fill=(255, 190, 60))
    return im.convert('RGBA')
_pbc = {}
def photo_brick(i, w, h, col):
    k = (i, w, h)
    if k not in _pbc:
        b = brick_sprite(w, h, col, 'plain', seed=20 + i).copy(); pad = (b.width - w) // 2
        m = max(8, h // 12); pic = picture(i, w - 2 * m, h - 2 * m)
        mask = Image.new('L', pic.size, 0); ImageDraw.Draw(mask).rounded_rectangle([0, 0, pic.width - 1, pic.height - 1], max(4, h // 14), fill=255)
        b.paste(pic, (pad + m, pad + m), mask); _pbc[k] = b
    return _pbc[k]
PCOL = [CORAL, MINT, GOLD, (95, 163, 176)]
def elf_hat(d, bx, by, s):
    d.polygon([(bx - s * .5, by), (bx - s * .2, by - s * .75), (bx + s * .45, by - s * 1.15), (bx + s * .15, by - s * .55), (bx + s * .5, by)], fill=(212, 47, 61))
    d.ellipse([bx - s * .58, by - s * .16, bx + s * .58, by + s * .16], fill=(255, 255, 255))
    d.ellipse([bx + s * .3, by - s * 1.32, bx + s * .64, by - s * .98], fill=(255, 255, 255))
def elf_figure(img, cx, yT, r, p):
    # the Wall Elf peeking over the top edge (yT) of a brick: only what is above yT shows; p = 0.2 hat tip .. 1 head and hands
    lay = Image.new('RGBA', (int(r * 8), int(r * 6))); d = ImageDraw.Draw(lay); ox, oy = r * 4, r * 6   # (ox, oy) = (cx, yT) on the layer
    brim = oy - p * r * 3.4 + r * 1.65; hy = brim + r * .75; skin = (242, 196, 155)
    for sd in (-1, 1): d.polygon([(ox + sd * r * .9, hy - r * .15), (ox + sd * r * 1.55, hy - r * .55), (ox + sd * r * .8, hy + r * .3)], fill=skin)
    d.ellipse([ox - r, hy - r, ox + r, hy + r], fill=skin)
    for sd in (-1, 1):
        d.ellipse([ox + sd * r * .5 - r * .2, hy + r * .1, ox + sd * r * .5 + r * .2, hy + r * .5], fill=(236, 160, 150))
        d.ellipse([ox + sd * r * .33 - r * .13, hy - r * .18, ox + sd * r * .33 + r * .13, hy + r * .08], fill=(42, 26, 18))
    d.arc([ox - r * .3, hy, ox + r * .3, hy + r * .6], 15, 165, fill=(122, 59, 34), width=max(2, int(r * .1)))
    elf_hat(d, ox, brim, r * 1.25)
    img.alpha_composite(lay, (int(cx - ox), int(yT - oy)))
    if p > .85:
        dd = ImageDraw.Draw(img)
        for sd in (-1, 1):
            hx = cx + sd * r * 1.05
            dd.rectangle([hx - r * .3, yT - r * .35, hx + r * .3, yT], fill=(46, 157, 79)); dd.ellipse([hx - r * .32, yT - r * .24, hx + r * .32, yT + r * .4], fill=skin)
def scene(img, spec, t, t0, lt, version):
    kind = spec[0]
    if kind == 'photobrick':
        i = spec[1]
        put(img, photo_brick(i, 600, 300, PCOL[i]), W / 2, 380, ease_out_back(lt / .3))
        if i == 0 and lt > 1.0: put(img, pill('Photo brick  R19', 64, INK, GOLD, 60, 130), W / 2, 620, ease_out_back((lt - 1.0) / .3))
        if i == 1 and lt > 1.0: put(img, pill('on the wall for everyone', 54, INK, MINT, 50, 116), W / 2, 620, ease_out_back((lt - 1.0) / .3))
        d = ImageDraw.Draw(img, 'RGBA')
        for j in range(8): a = t * 2 + j; sparkle(d, W / 2 + 400 * math.cos(a), 380 + 180 * math.sin(a * 1.3), 16, (255, 240, 170, 200))
        return
    if kind == 'elfwall':
        # a little wall; on the first line he shows just his hat tip, then he pops up
        p = .3 if spec[1] < 1 else .2 + .8 * clamp((lt - .3) / .35)
        bw, bh = 196, 86; cols = [CORAL, MINT, GOLD, (95, 163, 176), (106, 143, 90), (207, 133, 133)]
        for row in range(3):
            for c in range(5):
                x = W / 2 + (c - 2) * (bw + 10) + (bw / 2 if row % 2 else 0); y = 600 - row * (bh + 10)
                b = brick_sprite(bw, bh, cols[(row * 5 + c) % 6], 'plain', seed=row * 5 + c); put(img, b, x, y, 1, clamp(lt / .2) if spec[1] < 1 else 1)
                if row == 2 and c == 3:
                    elf_figure(img, x - bw * .1, y - bh / 2, 64, p)
        if spec[1] < 1 and lt > .8:
            d = ImageDraw.Draw(img); x = W / 2 + 1 * (bw + 10) - bw * .1; y = 600 - 2 * (bh + 10) - bh / 2 - 30; k = .5 + .5 * math.sin(t * 8)
            d.ellipse([x - 70 - 8 * k, y - 70 - 8 * k, x + 70 + 8 * k, y + 70 + 8 * k], outline=(255, 255, 255), width=6)
        return
    if kind == 'elfbrick':
        b = brick_sprite(600, 260, (70, 201, 107), 'plain', seed=31).copy(); elf_hat(ImageDraw.Draw(b), b.width * .8, b.height * .78, 150)
        put(img, b, W / 2, 380, ease_out_back(lt / .3))
        if lt > .9: put(img, pill('LEGENDARY Elf brick', 72, INK, GOLD, 64, 146), W / 2, 670, ease_out_back((lt - .9) / .3))
        d = ImageDraw.Draw(img, 'RGBA')
        for j in range(10): a = t * 2 + j; sparkle(d, W / 2 + 400 * math.cos(a), 380 + 180 * math.sin(a * 1.3), 18, (255, 240, 170, 210))
        return
    if kind == 'photowall':
        for j, (x, y, rot) in enumerate(((W / 2 - 250, 310, 6), (W / 2 + 250, 320, -5), (W / 2 - 230, 550, -4), (W / 2 + 240, 560, 5))):
            if lt > .15 + j * .3:
                put(img, photo_brick(j, 400, 200, PCOL[j]).rotate(rot, expand=True, resample=Image.BICUBIC), x, y, ease_out_back((lt - .15 - j * .3) / .3))
        return
    if kind == 'breaking':
        slam(img, 'BREAKING', 150, (255, 255, 255), 270, t, t0)
        put(img, pill('NEWS FROM THE WALL', 64, (255, 255, 255), RED, 50, 130), W / 2, 430, ease_out_back((lt - .3) / .3))
    elif kind == 'counter':
        n, sub = spec[1], spec[2]; v = int(n * clamp(lt / 1.0) ** .5) if n > 30 else min(n, int(max(0, lt) * 25) + 1)
        put(img, text_sprite(f'{v:,}', 230, CREAM), W / 2, 330, 1 + .05 * (v < n) * math.sin(t * 40))
        slam(img, sub, fit(sub, 72), MINT, 520, t, t0 + .4)
    elif kind == 'progress':
        tot, nx = spec[1], spec[2]
        slam(img, f'Brick #{nx:,} is', 80, CREAM, 220, t, t0)
        slam(img, f'{nx - tot} BRICKS AWAY', fit(f'{nx - tot} BRICKS AWAY', 120), GOLD, 360, t, t0 + .5)
        bw = 860; bar = Image.new('RGBA', (bw + 20, 70)); d = ImageDraw.Draw(bar)
        d.rounded_rectangle([0, 0, bw + 19, 69], 35, fill=(255, 255, 255, 70)); d.rounded_rectangle([10, 10, 10 + int(bw * tot / nx), 59], 25, fill=MINT + (255,))
        put(img, bar, W / 2, 520, 1, clamp((lt - .8) / .3))
        put(img, text_sprite(f'{tot:,} / {nx:,}', 60, CREAM), W / 2, 620, 1, clamp((lt - .8) / .3))
    elif kind == 'prize':
        slam(img, 'THE PRIZE', 110, GOLD, 200, t, t0)
        put(img, brick_sprite(520, 232, GOLD, 'gold', seed=9, label=f'#{spec[1]:,}', lsize=100), W / 2, 420, ease_out_back((lt - .3) / .3))
        if lt > 1.5: put(img, pill('+ 1 month Supporter FREE', 54, INK, MINT, 50, 116), W / 2, 640, ease_out_back((lt - 1.5) / .3))
        d = ImageDraw.Draw(img, 'RGBA')
        for i in range(10): a = t * 2 + i; sparkle(d, W / 2 + 360 * math.cos(a), 420 + 150 * math.sin(a * 1.3), 18, (255, 240, 170, 210))
    elif kind == 'versus':
        na, nb, sa, sb, scores = spec[1:6]
        slam(img, na.upper(), fit(na.upper(), 110, 900), MINT, 170, t, t0)
        put(img, pill('VS', 64, INK, GOLD, 46, 116), W / 2, 305, ease_out_back((lt - .25) / .3))
        slam(img, nb.upper(), fit(nb.upper(), 110, 900), CORAL, 440, t, t0 + .4)
        if scores:
            k = clamp((lt - .5) / .9); va, vb = int(round(sa * k)), int(round(sb * k))
            bw = 860; bar = Image.new('RGBA', (bw + 20, 70)); d = ImageDraw.Draw(bar)
            d.rounded_rectangle([0, 0, bw + 19, 69], 35, fill=CORAL + (255,))
            fa = .5 if sa + sb == 0 else sa / (sa + sb); xa = 10 + int(bw * (.5 + (fa - .5) * k))
            d.rounded_rectangle([10, 10, xa, 59], 25, fill=MINT + (255,))
            put(img, bar, W / 2, 550, 1, clamp((lt - .5) / .3))
            put(img, text_sprite(f'{va}', 96, MINT), W / 2 - 360, 645, 1, clamp((lt - .5) / .3))
            put(img, text_sprite(f'{vb}', 96, CORAL), W / 2 + 360, 645, 1, clamp((lt - .5) / .3))
    elif kind == 'headline':
        slam(img, spec[1], fit(spec[1], 130), CREAM, 260, t, t0); slam(img, spec[2], fit(spec[2], 130), GOLD, 420, t, t0 + .4)
    elif kind == 'brick':
        put(img, brick_sprite(560, 250, spec[2], 'gold' if spec[2] == GOLD else 'plain', seed=5, label=spec[1], lsize=110), W / 2, 380, ease_out_back(lt / .3))
        d = ImageDraw.Draw(img, 'RGBA')
        for i in range(8): a = t * 2 + i; sparkle(d, W / 2 + 380 * math.cos(a), 380 + 160 * math.sin(a * 1.3), 16, (255, 240, 170, 200))
    elif kind == 'pill':
        put(img, pill(spec[1], 64, CREAM, (20, 50, 60), 50, 120), W / 2, 280, ease_out_back(lt / .3))
        put(img, pill(spec[2], 96, (255, 255, 255), WA if spec[2] == 'WhatsApp' else CORAL, 70, 170), W / 2, 460, ease_out_back((lt - .3) / .3))
    elif kind == 'two':
        slam(img, 'You BOTH get', 96, CREAM, 220, t, t0)
        for i, (lab, x) in enumerate((('YOU', W / 2 - 230), ('FRIEND', W / 2 + 230))):
            if lt > .3 + i * .25:
                k = clamp((lt - .3 - i * .25) / .22); put(img, brick_sprite(400, 180, GOLD, 'gold', seed=i, label=lab, lsize=64), x, 480 - 500 * (1 - k) ** 2, 1)
    elif kind == 'streak':
        d = ImageDraw.Draw(img); flame(d, W / 2, 300, 2.4 + .1 * math.sin(t * 20))
        n = min(spec[1], 1 + int(max(0, lt) * 30)); put(img, pill(f'{n}-day streak', 90, INK, GOLD, 60, 170), W / 2, 540, ease_out_back(lt / .25))
    elif kind == 'rewards':
        for i, (lab, col, kd) in enumerate((('GLAZED', MINT, 'plain'), ('GOLD', GOLD, 'gold'), ('DIAMOND', (170, 220, 255), 'plain'))):
            if lt > .2 + i * .25: put(img, brick_sprite(300, 130, col, kd, seed=i, label=lab, lsize=48).rotate((1 - i) * 10, expand=True), W / 2 + (i - 1) * 310, 400 + abs(i - 1) * 30, ease_out_back((lt - .2 - i * .25) / .3))
    elif kind == 'letters':
        word, hit = spec[1], spec[2]; n = len(word); bw = min(150, int(960 / n)); x0 = W / 2 - (n - 1) * bw / 2
        for i, ch in enumerate(word):
            if lt < .15 * i: continue
            on = hit is None or i < hit
            col = (GOLD if (hit is not None and hit >= n) else CORAL) if on else (70, 80, 90)
            b = brick_sprite(bw - 10, int(bw * .9), col, 'gold' if col == GOLD else 'plain', seed=i, label=ch, lsize=int(bw * .55))
            put(img, b, x0 + i * bw, 380, ease_out_back((lt - .15 * i) / .3))
        if hit is not None and hit < n and lt > .3 * n:
            put(img, pill(f'{hit} of {n} in order', 56, INK, MINT, 50, 116), W / 2, 560, ease_out_back((lt - .3 * n) / .3))
        if hit is not None and hit >= n and lt > .3 * n:
            put(img, pill('SPELLED IT!', 70, INK, GOLD, 60, 140), W / 2, 570, ease_out_back((lt - .3 * n) / .3))
    elif kind == 'countdown':
        words, top = spec[1], spec[2]; per = max(.45, (spec_dur(t0) - .2) / max(1, len(words)))
        i = min(len(words) - 1, int(max(0, lt) / per)); k = (max(0, lt) - i * per) / per
        put(img, text_sprite(f'#{top - i}', 120, GOLD), W / 2, 200, ease_out_back(k / .3))
        put(img, brick_sprite(620, 220, [CORAL, MINT, (95, 163, 176), (106, 143, 90), (207, 133, 133)][i % 5], 'plain', seed=i, label=words[i], lsize=fit_lab(words[i])), W / 2, 420, ease_out_back(k / .25))
    elif kind == 'reveal':
        at = spec[2] if len(spec) > 2 else .9
        if lt < at:
            d = ImageDraw.Draw(img); put(img, text_sprite('#1', 160, GOLD), W / 2, 260, 1 + .05 * math.sin(t * 30))
        else:
            put(img, text_sprite('#1', 110, GOLD), W / 2, 170, 1)
            put(img, brick_sprite(680, 240, GOLD, 'gold', seed=1, label=spec[1], lsize=fit_lab(spec[1], 100)), W / 2, 420, ease_out_back((lt - at) / .3))
            dd = ImageDraw.Draw(img, 'RGBA')
            for i in range(10): a = t * 2 + i; sparkle(dd, W / 2 + 400 * math.cos(a), 420 + 170 * math.sin(a * 1.3), 18, (255, 240, 170, 210))
        flash(img, t, t0 + at, .15, .6)
    elif kind == 'timelapse':
        wk, start = spec[1], spec[2]; span = sum(durs[:2]) + .4
        prog = clamp((start * durs[0] + max(0, lt) + (0 if start == 0 else .4)) / span)
        allb = [(di, c) for di, d in enumerate(wk) for c in d[1]]; shown = int(len(allb) * prog)
        cols = 14; bw2, bh2 = 70, 34; rows = (len(allb) + cols - 1) // cols
        sc = min(1.0, 560 / max(1, rows * bh2)); x0 = W / 2 - cols * bw2 * sc / 2; ybot = 640
        dd = ImageDraw.Draw(img)
        for j in range(shown):
            r, c = divmod(j, cols); x = x0 + (c + (.5 if r % 2 else 0)) * bw2 * sc; y = ybot - (r + 1) * bh2 * sc
            col = allb[j][1]; col = tuple(int(col.lstrip('#')[k:k + 2], 16) for k in (0, 2, 4)) if isinstance(col, str) else col
            dd.rounded_rectangle([x + 2, y + 2, x + bw2 * sc - 2, y + bh2 * sc - 2], 4, fill=col)
        di = allb[shown - 1][0] if shown else 0
        put(img, text_sprite(wk[di][0], 96, GOLD), W / 2, 170, 1)
        put(img, pill(f'+{shown} bricks', 56, INK, MINT, 50, 112), W / 2, 700, 1)
    elif kind == 'cta':
        slam(img, spec[1], fit(spec[1], 120), CREAM, 220, t, t0); slam(img, spec[2], fit(spec[2], 190), GOLD, 390, t, t0 + .45)
        if lt > 1.0: put(img, pill(SITE, 52, INK, MINT, 50, 112), W / 2 - 150, 600, ease_out_back((lt - 1.0) / .3))
        if lt > 1.2: put(img, QR[version], W - 170, 660, ease_out_back((lt - 1.2) / .3))

def frame(t, version):
    k = max(0, line_at(t)); spec = LINES[k][1]; t0 = S[k]; lt = t - t0
    if WALL2D:
        cx, cy, z, dk = wall_shot(k, spec, lt); img, view = wall_view(cx, cy, z, dk)
    else:
        img = film(k, lt * FPS + 20, dark=.45 if spec[0] in ('prize', 'brick', 'pill', 'two', 'rewards') else .3, blur=10 if spec[0] in ('prize', 'two', 'rewards') else 0)
    shade(img, True, 420 if WALL2D else 760); shade(img, False, 900, 200)
    if WALL2D and spec[0] in REAL_KINDS:
        real_scene(img, spec, t, t0, lt, view); caption(img, t, 1480)
    elif spec[0] == 'phone':
        phone_scene(img, k, spec, t, t0, lt); caption(img, t, 1775)
    elif SHOW_BRIX: scene(img, spec, t, t0, lt, version)
    else:
        lay = Image.new('RGBA', (W, H)); scene(lay, spec, t, t0, lt, version); caption(lay, t)
        img.alpha_composite(lay.crop((0, 0, W, H - DY)), (0, DY))
    if k > 0: flash(img, t, t0)
    p = os.path.join(BRIX, f'f{min(int(TOTAL * FPS), int(round(t * FPS))):04d}.png')
    if os.path.exists(p):
        hm = Image.open(p).convert('RGBA'); img.alpha_composite(hm, (int(W / 2 - hm.width / 2 - (60 if spec[0] == 'cta' else 0)), int(H - hm.height + 30)))
    put(img, LOGO.resize((180, 130)), 120, 110)
    if SHOW_BRIX: caption(img, t)
    return img

def render(version, path):
    tmp = path + '.tmp.mp4'
    p = subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                          '-i', os.path.join(OUT, 'mix.wav'), '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '24', '-pix_fmt', 'yuv420p',
                          '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart', tmp], stdin=subprocess.PIPE)
    for f in range(int(TOTAL * FPS)): p.stdin.write(frame(f / FPS, version).convert('RGB').tobytes())
    p.stdin.close()
    if p.wait() == 0: os.replace(tmp, path)
if TEST:
    ts = [float(x) for x in TEST.split(',')]; m = Image.new('RGB', (270 * len(ts), 480))
    for i, x in enumerate(ts): m.paste(frame(x, 'main').convert('RGB').resize((270, 480)), (i * 270, 0))
    m.save(os.path.join(OUT, 'test.jpg')); print('test frames', theme, S); sys.exit()
date = s.get('date', 'today')
NAME = f'DailyBrick_{date}' + ('_App' if theme == 'app' else '')
render('main', os.path.join(OUT, f'{NAME}.mp4'))
render('tiktok', os.path.join(OUT, f'{NAME}_TikTok.mp4'))

# ---------------- YouTube version: the same video plus a short "subscribe" ending ----------------
SUB_TXT = "Subscribe for the daily wall update!"
fn = os.path.join(OUT, 'vo_sub.wav')
with wave.open(fn, 'wb') as w: voice.synthesize_wav(SUB_TXT, w, syn_config=SynthesisConfig(length_scale=0.92, noise_scale=0.62, noise_w_scale=0.75))
SUB_D = float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', fn]))
SUB_T = round(SUB_D + 1.6, 2); SUB_V = 0.3
raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', fn, '-f', 's16le', '-ac', '1', '-ar', str(SR), '-'])
x = np.frombuffer(raw, np.int16) / 32768.0; sv = np.zeros(int(SUB_T * SR) + SR); j = int(SUB_V * SR); sv[j:j + len(x)] += x
srms = np.array([np.sqrt(np.mean(sv[k * hop:(k + 1) * hop] ** 2) + 1e-12) for k in range(int(SUB_T * FPS) + 2)])
srms /= max(1e-6, np.percentile(srms[srms > 0.01], 95)); SM = np.convolve(np.clip((srms - .08) / .75, 0, 1) ** .8, [.25, .5, .25], 'same')
BRIX_SUB = os.path.join(OUT, 'brix_sub'); os.makedirs(BRIX_SUB, exist_ok=True)
async def film_sub(port):
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        exe = '/usr/bin/google-chrome' if os.path.exists('/usr/bin/google-chrome') else None
        br = await p.chromium.launch(executable_path=exe, args=['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
        pg = await br.new_page(viewport={'width': 1000, 'height': 1150})
        await pg.goto(f'http://127.0.0.1:{port}/brix.html'); await pg.wait_for_timeout(1500)
        for f in range(int(SUB_T * FPS) + 1):
            t = f / FPS; m = float(SM[min(len(SM) - 1, f)])
            await pg.evaluate('p => window.pose(p)', dict(mouth=m, blink=1.0 if abs(t - SUB_T + .5) < .06 else 0, brow=.6, pose='up' if t < SUB_V + SUB_D else 'wave',
                              wave=(math.sin(t * 9) - 1) / 2, tilt=3 * math.sin(t * 1.3) + 2 * m * math.sin(t * 7), turn=0, nod=.03 * m, bob=.02 * math.sin(t * 2.1)))
            await pg.screenshot(path=os.path.join(BRIX_SUB, f'f{f:04d}.png'), omit_background=True)
        await br.close()
if SHOW_BRIX: asyncio.run(film_sub(serve()))
def sub_button(t):
    b = Image.new('RGBA', (620, 150)); d = ImageDraw.Draw(b)
    d.rounded_rectangle([0, 0, 619, 149], 75, fill=(204, 0, 0, 255))
    sp = text_sprite('SUBSCRIBE', 80, (255, 255, 255), shadow=False); b.alpha_composite(sp, (310 - sp.width // 2, 75 - sp.height // 2))
    return b
def sub_frame(t):
    img = wall_view(WW / 2, (H / 2) / ZFIT + 300 + 60 * t, ZFIT * 1.05, .5)[0] if WALL2D else film(2, 40 + t * FPS, dark=.4); shade(img, True); shade(img, False, 900, 200)
    put(img, LOGO.resize((240, 173)), W / 2, 170 + DY, ease_out_back(t / .3))
    tapped = t > SUB_V + SUB_D * .6
    btn = sub_button(t)
    if tapped:   # after the tap: grey "SUBSCRIBED" with a bell
        btn = Image.new('RGBA', (620, 150)); d = ImageDraw.Draw(btn); d.rounded_rectangle([0, 0, 619, 149], 75, fill=(90, 90, 90, 255))
        sp = text_sprite('SUBSCRIBED', 70, (255, 255, 255), shadow=False); btn.alpha_composite(sp, (310 - sp.width // 2, 75 - sp.height // 2))
    put(img, btn, W / 2, 400 + DY, ease_out_back((t - .2) / .3) * (1 + .04 * math.sin(t * 8) * (not tapped)))
    slam(img, 'for the daily wall update', 60, CREAM, 540 + DY, t, .5)
    # a finger taps the button
    tt = SUB_V + SUB_D * .6
    if t > tt - .5 and t < tt + .6:
        k = clamp((t - (tt - .5)) / .5); fx, fy = W / 2 + 180, 400 + DY + 260 * (1 - ease_out(k))
        d = ImageDraw.Draw(img); d.ellipse([fx - 34, fy - 34, fx + 34, fy + 34], fill=(255, 255, 255, 220))
        if t > tt: r = 40 + 200 * (t - tt) / .6; d.ellipse([fx - r, fy - r, fx + r, fy + r], outline=(255, 255, 255, int(255 * (1 - (t - tt) / .6))), width=8)
    p = os.path.join(BRIX_SUB, f'f{min(int(SUB_T * FPS), int(round(t * FPS))):04d}.png')
    if os.path.exists(p):
        hm = Image.open(p).convert('RGBA'); img.alpha_composite(hm, (int(W / 2 - hm.width / 2), int(H - hm.height + 30)))
    put(img, LOGO.resize((180, 130)), 120, 110)
    return img
sub_mp4 = os.path.join(OUT, 'sub_end.mp4'); sub_wav = os.path.join(OUT, 'sub_end.wav')
# a soft music bed under the subscribe line
subprocess.check_call(['ffmpeg', '-y', '-v', 'error', '-i', os.path.join(OUT, 'mix.wav'), '-i', fn, '-filter_complex',
    f'[0:a]atrim=2:{2 + SUB_T:.2f},asetpts=N/SR/TB,volume=0.3[b];[1:a]adelay={int(SUB_V * 1000)}|{int(SUB_V * 1000)},volume=1.6[v];[b][v]amix=inputs=2:duration=first:normalize=0,afade=t=out:st={SUB_T - 0.6:.2f}:d=0.6',
    '-ar', '44100', '-ac', '2', sub_wav])
p = subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-i', sub_wav,
                      '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '24', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k', '-shortest', sub_mp4], stdin=subprocess.PIPE)
for f in range(int(SUB_T * FPS)): p.stdin.write(sub_frame(f / FPS).convert('RGB').tobytes())
p.stdin.close(); p.wait()
yt = os.path.join(OUT, f'{NAME}_YouTube.mp4')
subprocess.check_call(['ffmpeg', '-y', '-v', 'error', '-i', os.path.join(OUT, f'{NAME}.mp4'), '-i', sub_mp4, '-filter_complex',
    '[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[v][a]', '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '24', '-pix_fmt', 'yuv420p',
    '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', yt + '.tmp.mp4'])
os.replace(yt + '.tmp.mp4', yt)

# ---------------- captions for every platform ----------------
HOOK = {'funny': f"😂 We hit {s.get('milestone', 500)} bricks! Here are the 10 funniest words people wrote on the wall. Number 1 is a classic 🏆",
        'challenge': f"🧩 WEEKLY CHALLENGE: this week's secret word is {WEEK_WORD}! Write ONE letter of it on your brick. Can the wall spell it in order by Saturday?",
        'challenge_result': f"🧩 Secret word results: the word was {WEEK_WORD}, and the wall got {spelled(WEEK_WORD, s.get('letters', []))} of {len(WEEK_WORD)} letters in order! New word on Monday.",
        'timelapse': f"⏩ The real Daily Brick wall's week in seconds: {sum(len(d[1]) for d in s.get('week', []))} new bricks in 7 days! Thank you, builders 🧱",
        'race': f"🚨 Brick #{nxt:,} is only {left} bricks away, and whoever places it wins a FREE Gold brick + a month of Supporter! 🏆" if left <= 60 else
                f"🚨 The race to brick #{nxt:,} is on! {left} bricks to go (about {ETA} days at this pace), and whoever places it wins a FREE Gold brick + a month of Supporter 🏆",
        'comment': "💬 Comment ONE word 👇 The best ones go up on real bricks on the Daily Brick wall, and we'll show you where.",
        'built': (f"💬 You commented, we built it: “{BUILT[0][1]}” is now on brick #{BUILT[0][0] + 1} of the Daily Brick wall" + (f" (thanks {BUILT[0][2]}!)" if BUILT[0][2] else '') + (f", and “{BUILT[1][1]}” on brick #{BUILT[1][0] + 1}" if len(BUILT) > 1 else '') + " 🧱") if theme == 'built' else '',
        'wall': f"🧱 Wall update: {total:,} bricks from {s['users']} builders, and {s['today']} went up today alone!",
        'invite': "🎁 Invite a friend to Daily Brick and you BOTH get a free Gold brick (up to 20 friends)!",
        'streak': f"🔥 Our best builder is on a {s['best_streak']}-day streak! 7 days = a Glazed brick, 30 days = a Gold one.",
        'elf': "🧝 An elf is hiding on the Daily Brick wall! Every day he hides behind a different brick. Spot his red hat and tap him first to win a legendary Elf brick. One winner a day!",
        'photo': "📸 Did you know your brick can carry a picture? Add a photo of your pet, family or favourite place to today's brick for just R19, and it stays on the wall for everyone to see!",
        'app': "📱 How Daily Brick works: one free brick a day. Pick a colour, write a word, tap place, and it's on the wall for everyone to see! Keep a streak going for free rewards, and invite a friend so you BOTH get a free Gold brick.",
        'mystery': f"🤔 Someone wrote “{CW}” on brick #{CI + 1} of the Daily Brick wall… and we still have no idea why. {total:,} bricks, each one written by a stranger." if theme in CURIO else '',
        'hunt': f"🔎 Somewhere on the Daily Brick wall, someone wrote “{CW}”. It's hiding among {total:,} bricks. Clue: a {CCOL} brick, placed on a {CDAY} 👀" if theme in CURIO else '',
        'zoomout': f"🧱 This is one brick. One person, one word, one day. Now {s['users']} strangers do it every day, and the wall has {total:,} bricks…" if theme in CURIO else '',
        'versus': (f"⚔️ BUSINESS CHALLENGE RESULT: {s['versus']['a']} {s['versus'].get('score_a', 0)}, {s['versus']['b']} {s['versus'].get('score_b', 0)}! " + (f"{VLEAD} wins 🏆" if s['versus'].get('score_a') != s['versus'].get('score_b') else "It's a draw 🤝")
                   if s.get('versus', {}).get('ended') else
                   f"⚔️ BUSINESS CHALLENGE: {s['versus']['a']} vs {s['versus']['b']}! Score so far {s['versus'].get('score_a', 0)}–{s['versus'].get('score_b', 0)}. Every day you place a free brick for your team = 1 point.") if theme == 'versus' else '',
        'towers': "🏰 Own a business? Every 70 bricks a new tower goes up, and your logo can be on it for R99 / 30 days."}[theme]
CTA = {'comment': 'Or place your own brick now, free:', 'built': 'Comment a word for the next one 👇 or place your own, free:', 'versus': ('Want your business in the next one?' if s.get('versus', {}).get('ended') else 'Pick a side!'), 'mystery': 'What would you write?', 'hunt': 'Can you find it? Comment when you do!', 'zoomout': "Where's YOUR brick?", 'app': 'Place your first brick today, it\'s free!', 'funny': 'What will you write?', 'challenge': 'Grab a letter!', 'challenge_result': 'Keep building!', 'timelapse': 'Add yours next week!', 'race': 'Will it be you?', 'wall': 'Your free brick for today is waiting.', 'invite': 'Start sharing today!', 'streak': 'Start your streak today, it\'s free!', 'towers': 'Claim your tower before someone else does!', 'photo': 'Put your picture on the wall today!', 'elf': 'Can you find him today?'}[theme]
TAGS = '#DailyBrick #SouthAfrica #Mzansi'
caps = {
 'facebook': f"{HOOK}\n{CTA} 👉 https://{SITE}/?src=fb\n{TAGS}",
 'instagram': f"{HOOK}\n{CTA} 👆 Link in bio\n#DailyBrick #OneBrickADay #SouthAfrica #Mzansi #reels",
 'tiktok': f"{(HOOK.split('!')[0] + '!') if '!' in HOOK and theme not in CURIO else HOOK} 🧱 Scan the QR at the end (free) #DailyBrick #fyp #SouthAfrica #Mzansi #foryou",
 'whatsapp': f"{HOOK} {CTA} It takes 30 seconds 👉 https://{SITE}/?src=wa",
 'youtube_title': {'mystery': f"🤔 Why Would Someone Write “{CW}” On Our Wall? #DailyBrick #Shorts" if theme in CURIO else '', 'hunt': f"🔎 Can You Find “{CW}” Among {total:,} Bricks? #DailyBrick #Shorts" if theme in CURIO else '', 'zoomout': f"🧱 What {s['users']} Strangers Built One Brick At A Time #DailyBrick #Shorts", 'app': "📱 How Daily Brick Works In 20 Seconds #DailyBrick #Shorts", 'funny': "😂 The Funniest Words In Our First 500 Bricks #DailyBrick #Shorts", 'challenge': f"🧩 Can We Spell {WEEK_WORD} With Bricks? #DailyBrick #Shorts", 'challenge_result': f"🧩 Did The Wall Spell {WEEK_WORD}? #DailyBrick #Shorts", 'timelapse': "⏩ One Week Of Building In 15 Seconds #DailyBrick #Shorts", 'race': (f"🚨 Brick #{nxt} Is Almost Here! #DailyBrick #Shorts" if left <= 60 else f"🚨 Who Will Place Brick #{nxt}? #DailyBrick #Shorts"), 'wall': "🧱 Daily Brick Wall Update #DailyBrick #Shorts", 'invite': "🎁 Free Gold Brick For You AND A Friend #DailyBrick #Shorts", 'streak': f"🔥 A {s['best_streak']}-Day Streak! #DailyBrick #Shorts", 'towers': "🏰 Put Your Logo On The Wall #DailyBrick #Shorts", 'comment': "💬 Comment One Word And We'll Put It On Our Wall #DailyBrick #Shorts", 'built': (f"💬 You Commented “{BUILT[0][1]}”, So We Built It #DailyBrick #Shorts" if theme == 'built' else ''), 'versus': (f"⚔️ {s['versus']['a']} vs {s['versus']['b']}: " + ('Who Won?' if s['versus'].get('ended') else 'Who Builds More?') + " #DailyBrick #Shorts") if theme == 'versus' else '', 'photo': "📸 Put Your Photo On A Brick! #DailyBrick #Shorts", 'elf': "🧝 Can You Find The Elf Hiding On Our Wall? #DailyBrick #Shorts"}[theme][:100],
 'youtube_description': f"{HOOK} {CTA} https://{SITE}/?src=yt\n🔔 Subscribe for the daily wall update!\n{TAGS}",
}
if theme == 'versus' and not s['versus'].get('ended') and s['versus'].get('slug_a') and s['versus'].get('slug_b'):
    # the team links, where links work (people who open one build for that side)
    _tl = f"Team {s['versus']['a']} 👉 https://{SITE}/?team={s['versus']['slug_a']}\nTeam {s['versus']['b']} 👉 https://{SITE}/?team={s['versus']['slug_b']}"
    caps['facebook'] = f"{HOOK}\nPick a side:\n{_tl}\n{TAGS}"
    caps['whatsapp'] = f"{HOOK} Pick a side, it takes 30 seconds:\n{_tl}"
    caps['youtube_description'] = f"{HOOK} Pick a side:\n{_tl}\n🔔 Subscribe for the daily wall update!\n{TAGS}"
json.dump({'theme': theme, 'captions': caps, 'main': f'{NAME}.mp4', 'tiktok': f'{NAME}_TikTok.mp4', 'youtube': f'{NAME}_YouTube.mp4'}, open(os.path.join(OUT, 'result.json'), 'w'), ensure_ascii=False, indent=1)
with open(os.path.join(OUT, 'captions.txt'), 'w') as f:
    f.write(f"Daily Brick video for {date} (theme: {theme})\n\nFACEBOOK\n{caps['facebook']}\n\nINSTAGRAM (link in bio)\n{caps['instagram']}\n\nTIKTOK (post the TikTok version)\n{caps['tiktok']}\nPinned comment: {SITE}\n\nWHATSAPP\n{caps['whatsapp']}\n\nYOUTUBE SHORTS (post the YouTube version)\nTitle: {caps['youtube_title']}\nDescription: {caps['youtube_description']}\n")
print('done', theme, TOTAL)
