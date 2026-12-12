"""Posts bm3racing.com's new stories and new channel videos on Instagram (4:5 feed post + Stories frame).

The site lists what is missing (/api/writer/ig/todo); the art is drawn here with Pillow (same layout as js/igart.js, which the
admin page uses) and uploaded with the writer key, which the site uses to post through the Graph API. No browser needed.
Run by GitHub Actions every 5 min (repository bm3-instagram, a copy made by tools/sync_runner.py; env BM3_WRITER_TOKEN, BM3_IG_DIR)
and by the bm3-news-drafts scheduled task after it publishes.
Pause everything with the KV key ig:pause. Needs Pillow (already installed for the AMS2 tools).

  python tools/ig_auto.py          post what is missing
  python tools/ig_auto.py --dry    only draw the images into the log folder (nothing is posted)
"""
import html, http.client, io, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

from PIL import Image, ImageDraw, ImageFont

SITE = 'https://bm3racing.com'
TOKEN_FILE = r'E:\Dev\launch-drafts\news\draft-token.txt'
LOG_DIR = os.environ.get('BM3_IG_DIR') or r'E:\Dev\launch-drafts\news\ig_auto'
UA = 'bm3-ig-auto/1'


def log(*a):
    os.makedirs(LOG_DIR, exist_ok=True)
    line = time.strftime('%Y-%m-%d %H:%M:%S ') + ' '.join(str(x) for x in a)
    print(line)
    with open(os.path.join(LOG_DIR, 'ig_auto.log'), 'a', encoding='utf-8') as f:
        f.write(line + '\n')


MON = 'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split()
CAT = {'f1': 'FORMULA 1', 'motogp': 'MOTOGP', 'nascar': 'NASCAR', 'indycar': 'INDYCAR', 'sim': 'SIM RACING', 'other': 'MOTORSPORT'}
COL = {'bg': (15, 16, 17), 'ink': (247, 248, 248), 'muted': (156, 163, 175), 'lime': (224, 255, 55), 'dark': (10, 11, 12), 'credit': (229, 231, 235)}
FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'fonts', 'RedditSans-VF.ttf')


def fetch(url):
    req = urllib.request.Request(url if url.startswith('http') else SITE + url, headers={'user-agent': UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def font(weight, size):
    f = ImageFont.truetype(FONT, size)
    f.set_variation_by_axes([weight])
    return f


DAYS = 'Mon Tue Wed Thu Fri Sat Sun'.split()


def when(iso, hours):
    """'Fri 4 · 09:30' for a UTC time shifted by a fixed offset.
    shortcut: Brasília is a fixed UTC-3 (no daylight saving since 2019); use zoneinfo + tzdata if that ever changes."""
    import datetime
    t = datetime.datetime.strptime(iso, '%Y-%m-%dT%H:%M:%SZ') + datetime.timedelta(hours=hours)
    return '%s %d · %02d:%02d' % (DAYS[t.weekday()], t.day, t.hour, t.minute)


def draw_sched(job):
    """A race weekend's schedule (story field sched): title, then one row per session with the time in UTC and in Brasília.
    shortcut: drawn only here; the admin page (js/igart.js) still draws the photo layout for a schedule if posted by hand."""
    story = job['fmt'] == 'story'
    W, H, PAD = 1080, (1920 if story else 1350), 64
    cv = Image.new('RGB', (W, H), COL['bg'])
    d = ImageDraw.Draw(cv)
    y = (250 if story else 110)
    tag = CAT.get(job['cat'], 'NEWS')
    f = font(700, 28)
    tw = d.textlength(tag, font=f) + 40
    d.rounded_rectangle((PAD, y - 26, PAD + tw, y + 26), radius=26, fill=COL['lime'])
    d.text((PAD + 20, y + 1), tag, font=f, fill=COL['dark'], anchor='lm')
    d.text((PAD + tw + 24, y + 1), 'WEEKEND SCHEDULE', font=font(600, 28), fill=COL['muted'], anchor='lm')
    maxw = W - 2 * PAD
    for size in range(72, 43, -4):  # whole words only, at most 3 lines
        f = font(700, size)
        lines, cur = [], ''
        for w in job['title'].split():
            t2 = (cur + ' ' + w).strip()
            if d.textlength(t2, font=f) <= maxw or not cur:
                cur = t2
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
        if len(lines) <= 3 and all(d.textlength(l, font=f) <= maxw for l in lines):
            break
    lh, ty = round(size * 1.12), y + 60
    for i, l in enumerate(lines[:3]):
        d.text((PAD, ty + i * lh), l, font=f, fill=COL['ink'], anchor='la')
    rows = job['sched']
    top = ty + min(len(lines), 3) * lh + 56
    bottom = H - (560 if story else 150)  # room for the footer (and, in a Story, the address box)
    rh = min(104, (bottom - top - 50) // len(rows))
    c1, c2 = W - PAD - 290, W - PAD  # right edges of the UTC and Brasília columns
    hf = font(600, 24)
    d.text((PAD, top), 'SESSION', font=hf, fill=COL['muted'], anchor='ls')
    d.text((c1, top), 'UTC', font=hf, fill=COL['muted'], anchor='rs')
    d.text((c2, top), 'BRASÍLIA', font=hf, fill=COL['muted'], anchor='rs')
    sf, tf = font(600, min(40, rh // 2 + 4)), font(500, min(34, rh // 2))
    for i, r in enumerate(rows):
        ry = top + 24 + i * rh
        d.line((PAD, ry, W - PAD, ry), fill=(37, 39, 43), width=2)
        mid = ry + rh // 2
        race = r['en'].lower() in ('race', 'grand prix', 'sprint')  # the sessions that count go in lime: the one accent
        d.text((PAD, mid), r['en'], font=sf, fill=COL['lime'] if race else COL['ink'], anchor='lm')
        d.text((c1, mid), when(r['at'], 0), font=tf, fill=COL['muted'], anchor='rm')
        d.text((c2, mid), when(r['at'], -3), font=tf, fill=COL['ink'], anchor='rm')
    if story:
        by = H - 470
        addr = 'bm3racing.com/news/' + job['ref']
        d.text((PAD, by), 'Full schedule', font=font(600, 38), fill=COL['muted'], anchor='la')
        f = font(700, 44)
        aw = min(d.textlength(addr, font=f) + 56, maxw)
        d.rounded_rectangle((PAD, by + 64, PAD + aw, by + 152), radius=44, fill=COL['lime'])
        d.text((PAD + 28, by + 109), addr, font=f, fill=COL['dark'], anchor='lm')
        d.text((PAD, by + 180), 'Link in bio @bm3racing', font=font(600, 34), fill=COL['ink'], anchor='la')
    fy = H - (150 if story else 64)
    try:
        logo = Image.open(io.BytesIO(fetch('/img/bm3-logo-clear.png'))).convert('RGBA')
        lw = 260
        logo = logo.resize((lw, round(lw * logo.height / logo.width)), Image.LANCZOS)
        cv.paste(logo, (PAD, round(fy - logo.height / 2)), logo)
    except Exception:
        pass
    d.text((W - PAD, fy), 'bm3racing.com', font=font(600, 30), fill=COL['muted'], anchor='rm')
    out = io.BytesIO()
    cv.save(out, 'JPEG', quality=90)
    return out.getvalue()


# team colours for the thin bar beside a driver or a team (colour only, never a team's logo)
TEAM_COL = {'mclaren': (255, 128, 0), 'mercedes': (39, 244, 210), 'red bull': (54, 113, 198), 'ferrari': (232, 0, 45), 'williams': (100, 196, 255),
            'racing bulls': (102, 146, 255), 'aston martin': (34, 153, 113), 'haas': (182, 186, 189), 'audi': (192, 192, 200), 'alpine': (0, 147, 204),
            'cadillac': (170, 170, 173)}
LINE = (37, 39, 43)


def team_col(name):
    n = (name or '').lower()
    for k, c in TEAM_COL.items():
        if k in n:
            return c
    return COL['muted']


def frame(story):
    W, H = 1080, (1920 if story else 1350)
    cv = Image.new('RGB', (W, H), COL['bg'])
    return cv, ImageDraw.Draw(cv), W, H


def head(d, x, y, cat, label):
    tag = CAT.get(cat, 'NEWS')
    f = font(700, 28)
    tw = d.textlength(tag, font=f) + 40
    d.rounded_rectangle((x, y - 26, x + tw, y + 26), radius=26, fill=COL['lime'])
    d.text((x + 20, y + 1), tag, font=f, fill=COL['dark'], anchor='lm')
    d.text((x + tw + 24, y + 1), label, font=font(600, 28), fill=COL['muted'], anchor='lm')


def fit(d, text, weight, size, maxw, low=24):
    while size > low and d.textlength(text, font=font(weight, size)) > maxw:
        size -= 2
    return font(weight, size)


def foot(cv, d, W, H, story):
    fy = H - (150 if story else 64)
    try:
        logo = Image.open(io.BytesIO(fetch('/img/bm3-logo-clear.png'))).convert('RGBA')
        logo = logo.resize((260, round(260 * logo.height / logo.width)), Image.LANCZOS)
        cv.paste(logo, (64, round(fy - logo.height / 2)), logo)
    except Exception:
        pass
    d.text((W - 64, fy), 'bm3racing.com', font=font(600, 30), fill=COL['muted'], anchor='rm')


def jpeg(cv):
    out = io.BytesIO()
    cv.save(out, 'JPEG', quality=90)
    return out.getvalue()


def draw_results(job):
    """A session's classification as a Stories frame. data: {event, session, cols: [5 headers], rows: [[pos, code, team, time, laps]], source}"""
    data = job['data']
    cv, d, W, H = frame(True)
    PAD = 64
    head(d, PAD, 250, job['cat'], 'RESULTS')
    d.text((PAD, 310), data['event'], font=fit(d, data['event'], 700, 60, W - 2 * PAD), fill=COL['ink'], anchor='la')
    d.text((PAD, 392), data['session'], font=font(600, 40), fill=COL['lime'], anchor='la')
    rows = data['rows'][:22]
    top, bottom = 500, H - 230
    rh = min(64, (bottom - top - 40) // max(len(rows), 1))
    xs = {'pos': PAD + 46, 'bar': PAD + 66, 'code': PAD + 84, 'team': PAD + 210, 'time': W - PAD - 130, 'laps': W - PAD}
    hf = font(600, 22)
    c = data['cols']
    d.text((xs['pos'], top), c[0], font=hf, fill=COL['muted'], anchor='rs')
    d.text((xs['code'], top), c[1], font=hf, fill=COL['muted'], anchor='ls')
    d.text((xs['team'], top), c[2], font=hf, fill=COL['muted'], anchor='ls')
    d.text((xs['time'], top), c[3], font=hf, fill=COL['muted'], anchor='rs')
    d.text((xs['laps'], top), c[4], font=hf, fill=COL['muted'], anchor='rs')
    big, small = font(700, min(34, rh // 2 + 6)), font(500, min(28, rh // 2 + 2))
    for i, r in enumerate(rows):
        y0 = top + 18 + i * rh
        d.line((PAD, y0, W - PAD, y0), fill=LINE, width=2)
        mid = y0 + rh // 2
        d.text((xs['pos'], mid), r[0], font=big, fill=COL['ink'], anchor='rm')
        d.rectangle((xs['bar'], mid - rh // 3, xs['bar'] + 6, mid + rh // 3), fill=tuple(int(r[5][k:k + 2], 16) for k in (0, 2, 4)) if len(r) > 5 and len(r[5]) == 6 else team_col(r[2]))
        d.text((xs['code'], mid), r[1], font=big, fill=COL['ink'], anchor='lm')
        d.text((xs['team'], mid), r[2], font=fit(d, r[2], 500, min(28, rh // 2 + 2), xs['time'] - xs['team'] - 200, 18), fill=COL['muted'], anchor='lm')
        d.text((xs['time'], mid), r[3], font=big if i == 0 else small, fill=COL['lime'] if i == 0 else COL['ink'], anchor='rm')
        d.text((xs['laps'], mid), r[4], font=small, fill=COL['muted'], anchor='rm')
    d.text((PAD, top + 18 + len(rows) * rh + 34), data.get('source', ''), font=font(500, 24), fill=COL['muted'], anchor='la')
    foot(cv, d, W, H, True)
    return jpeg(cv)


# top view of a generic open-wheel car, nose to the left, drawn here (not anyone's drawing). Shapes in units: u along the car (0..1),
# v across it (-0.5..0.5 of the car's width); each upgrade zone lights up its shapes in lime.
def _m(pts):  # mirror a left-side shape to the right side
    return [(u, -v) for u, v in pts]


SIDEPOD = [(0.37, 0.12), (0.41, 0.27), (0.47, 0.31), (0.58, 0.31), (0.68, 0.22), (0.73, 0.12)]
CAR = [  # (zone, kind, points) drawn in this order
    ('floor', 'poly', [(0.30, 0.18), (0.36, 0.34), (0.74, 0.34), (0.87, 0.24), (0.87, -0.24), (0.74, -0.34), (0.36, -0.34), (0.30, -0.18)]),
    ('diffuser', 'poly', [(0.84, 0.25), (0.91, 0.27), (0.91, -0.27), (0.84, -0.25)]),
    ('front-wing', 'poly', [(0.015, 0.41), (0.075, 0.41), (0.085, 0.10), (0.075, -0.41), (0.015, -0.41), (0.03, 0.0)]),
    ('front-endplate', 'poly', [(0.0, 0.405), (0.09, 0.405), (0.09, 0.44), (0.0, 0.44)]),
    ('front-endplate', 'poly', _m([(0.0, 0.405), (0.09, 0.405), (0.09, 0.44), (0.0, 0.44)])),
    ('nose', 'poly', [(0.035, 0.03), (0.06, 0.045), (0.30, 0.085), (0.30, -0.085), (0.06, -0.045), (0.035, -0.03)]),
    ('suspension', 'line', [(0.21, 0.08), (0.185, 0.30)]), ('suspension', 'line', [(0.25, 0.09), (0.19, 0.30)]),
    ('suspension', 'line', _m([(0.21, 0.08), (0.185, 0.30)])), ('suspension', 'line', _m([(0.25, 0.09), (0.19, 0.30)])),
    ('suspension', 'line', [(0.80, 0.10), (0.815, 0.31)]), ('suspension', 'line', _m([(0.80, 0.10), (0.815, 0.31)])),
    ('front-corner', 'poly', [(0.14, 0.255), (0.235, 0.255), (0.235, 0.305), (0.14, 0.305)]),
    ('front-corner', 'poly', _m([(0.14, 0.255), (0.235, 0.255), (0.235, 0.305), (0.14, 0.305)])),
    ('rear-corner', 'poly', [(0.765, 0.26), (0.865, 0.26), (0.865, 0.31), (0.765, 0.31)]),
    ('rear-corner', 'poly', _m([(0.765, 0.26), (0.865, 0.26), (0.865, 0.31), (0.765, 0.31)])),
    ('wheel', 'rrect', [(0.12, 0.305), (0.255, 0.465)]), ('wheel', 'rrect', [(0.12, -0.465), (0.255, -0.305)]),
    ('wheel', 'rrect', [(0.74, 0.31), (0.89, 0.49)]), ('wheel', 'rrect', [(0.74, -0.49), (0.89, -0.31)]),
    ('sidepod', 'poly', SIDEPOD), ('sidepod', 'poly', _m(SIDEPOD)),
    ('chassis', 'poly', [(0.28, 0.095), (0.40, 0.13), (0.62, 0.125), (0.62, -0.125), (0.40, -0.13), (0.28, -0.095)]),
    ('engine-cover', 'poly', [(0.60, 0.125), (0.75, 0.10), (0.88, 0.045), (0.88, -0.045), (0.75, -0.10), (0.60, -0.125)]),
    ('cockpit', 'ellipse', [(0.41, -0.065), (0.53, 0.065)]),
    ('mirror', 'ellipse', [(0.40, 0.15), (0.44, 0.20)]), ('mirror', 'ellipse', [(0.40, -0.20), (0.44, -0.15)]),
    ('rear-wing', 'poly', [(0.905, 0.33), (0.975, 0.33), (0.975, -0.33), (0.905, -0.33)]),
    ('rear-endplate', 'poly', [(0.895, 0.33), (0.985, 0.33), (0.985, 0.36), (0.895, 0.36)]),
    ('rear-endplate', 'poly', _m([(0.895, 0.33), (0.985, 0.33), (0.985, 0.36), (0.895, 0.36)])),
]
CAR_ZONES = {z for z, _, _ in CAR} - {'wheel', 'cockpit'}  # what the writer may name in "zone"


def car_top(cv, x, y, w, zones):
    """draws the car at (x, y), w wide, 3x supersampled; returns its height"""
    S, h = 3, w * 0.46
    img = Image.new('RGBA', (int(w * S) + 8, int(h * S) + 8), (0, 0, 0, 0))
    o = ImageDraw.Draw(img)
    P = lambda u, v: (4 + u * w * S, 4 + (0.5 + v) * h * S)
    for zone, kind, pts in CAR:
        on = zone in zones or (zone == 'front-endplate' and 'front-wing' in zones) or (zone == 'rear-endplate' and 'rear-wing' in zones)  # a wing includes its endplates
        line = COL['lime'] + (255,) if on else (132, 136, 146, 255)
        fill = COL['lime'] + (70,) if on else ((44, 46, 51, 255) if zone == 'wheel' else (22, 23, 26, 255))
        lw = (5 if on else 3) * S // 2
        if kind == 'poly':
            o.polygon([P(*q) for q in pts], fill=fill, outline=line, width=lw)
        elif kind == 'line':
            o.line([P(*q) for q in pts], fill=line, width=lw)
        elif kind == 'rrect':
            (a0, b0), (a1, b1) = pts
            o.rounded_rectangle((*P(a0, b0), *P(a1, b1)), radius=int(0.035 * w * S), fill=fill, outline=line, width=lw)
        else:
            (a0, b0), (a1, b1) = pts
            o.ellipse((*P(a0, b0), *P(a1, b1)), fill=fill, outline=line, width=lw)
    img = img.resize((img.width // S, img.height // S), Image.LANCZOS)
    cv.paste(img, (int(x), int(y)), img)
    return h


def draw_upgrades(job):
    """FIA car presentation submissions: a cover and one slide per team (post, 4:5), or the cover alone (Stories frame).
    data: {event, teams: [{team, items: [{part, zone, reason, change}]}], none: [team names], source}"""
    data, story = job['data'], job['fmt'] == 'story'
    teams = data['teams']
    PAD = 64

    def cover(story):
        cv, d, W, H = frame(story)
        y = 250 if story else 110
        head(d, PAD, y, job['cat'], 'CAR UPGRADES')
        d.text((PAD, y + 60), data['event'], font=fit(d, data['event'], 700, 64, W - 2 * PAD), fill=COL['ink'], anchor='la')
        n = sum(len(t['items']) for t in teams)
        d.text((PAD, y + 146), '%d team%s · %d upgrade%s' % (len(teams), '' if len(teams) == 1 else 's', n, '' if n == 1 else 's'),
               font=font(600, 40), fill=COL['lime'], anchor='la')
        yy = y + 240
        rh = 112 if story else min(112, (H - 330 - yy) // max(len(teams), 1))
        for t in teams:
            d.line((PAD, yy, W - PAD, yy), fill=LINE, width=2)
            d.rectangle((PAD, yy + 22, PAD + 6, yy + rh - 22), fill=team_col(t['team']))
            d.text((PAD + 26, yy + rh // 2 - 18), t['team'], font=font(700, 38), fill=COL['ink'], anchor='lm')
            parts = ', '.join(i['part'] for i in t['items'])
            d.text((PAD + 26, yy + rh // 2 + 22), parts, font=fit(d, parts, 500, 28, W - 2 * PAD - 26, 18), fill=COL['muted'], anchor='lm')
            yy += rh
        d.line((PAD, yy, W - PAD, yy), fill=LINE, width=2)
        if data.get('none'):
            txt = 'No upgrades: ' + ', '.join(data['none'])
            f = font(500, 26)
            words, line, ly = txt.split(), '', yy + 40
            for w_ in words:  # wrap the list of teams without upgrades
                if d.textlength((line + ' ' + w_).strip(), font=f) > W - 2 * PAD:
                    d.text((PAD, ly), line, font=f, fill=COL['muted'], anchor='la')
                    line, ly = w_, ly + 38
                else:
                    line = (line + ' ' + w_).strip()
            d.text((PAD, ly), line, font=f, fill=COL['muted'], anchor='la')
            yy = ly + 38
        d.text((PAD, yy + 30), data.get('source', ''), font=font(500, 24), fill=COL['muted'], anchor='la')
        if story:
            d.text((PAD, H - 330), 'Swipe through the details on our feed', font=font(600, 34), fill=COL['ink'], anchor='la')
        foot(cv, d, W, H, story)
        return jpeg(cv)

    if story:
        return cover(True)
    slides = [cover(False)]
    pages = [(t, t['items'][k:k + 2], k // 2 + 1, (len(t['items']) + 1) // 2) for t in teams for k in range(0, len(t['items']), 2)]
    for t, items, pg, npg in pages:  # two upgrades per slide, so the text always fits
        cv, d, W, H = frame(False)
        head(d, PAD, 110, job['cat'], 'CAR UPGRADES · ' + data['event'].upper().replace(' GRAND PRIX', ' GP'))
        d.rectangle((PAD, 170, PAD + 8, 236), fill=team_col(t['team']))
        d.text((PAD + 30, 203), t['team'], font=fit(d, t['team'], 700, 64, W - 2 * PAD - 30), fill=COL['ink'], anchor='lm')
        n = len(t['items'])
        d.text((PAD + 30, 262), '%d upgrade%s' % (n, '' if n == 1 else 's') + (' · %d/%d' % (pg, npg) if npg > 1 else ''), font=font(600, 32), fill=COL['lime'], anchor='la')
        zones = {i['zone'] for i in items}
        ch = car_top(cv, PAD + 40, 330, W - 2 * PAD - 80, zones)
        d = ImageDraw.Draw(cv)
        yy = 330 + ch + 50
        for i in items:
            d.line((PAD, yy, W - PAD, yy), fill=LINE, width=2)
            d.text((PAD, yy + 28), i['part'], font=font(700, 38), fill=COL['ink'], anchor='la')
            d.text((PAD, yy + 80), i['reason'].upper(), font=font(600, 22), fill=COL['muted'], anchor='la')
            f = font(500, 30)
            line, ly = '', yy + 120
            for w_ in i['change'].split():
                if d.textlength((line + ' ' + w_).strip(), font=f) > W - 2 * PAD:
                    d.text((PAD, ly), line, font=f, fill=COL['ink'], anchor='la')
                    line, ly = w_, ly + 42
                else:
                    line = (line + ' ' + w_).strip()
            d.text((PAD, ly), line, font=f, fill=COL['ink'], anchor='la')
            yy = ly + 70
        d.text((PAD, H - 130), data.get('source', ''), font=font(500, 24), fill=COL['muted'], anchor='la')
        foot(cv, d, W, H, False)
        slides.append(jpeg(cv))
    return slides[:10]


def draw(job):
    """The same art as js/igart.js (the admin page draws it in the browser): 1080x1350 post or 1080x1920 Story.
    Returns one JPEG, or a list of JPEGs for a carousel (car upgrades)."""
    if job['kind'] == 'results':
        return draw_results(job)
    if job['kind'] == 'upgrades':
        return draw_upgrades(job)
    if job.get('sched'):
        return draw_sched(job)
    story, video = job['fmt'] == 'story', job['kind'] == 'video'
    W, PAD = 1080, 64
    H, IMG_H = (1920, 1010) if story else (1350, 790)
    photo = job.get('photo') or {}
    src = '/api/thumb/%s/max?t=%d' % (job['ref'], time.time()) if video else (photo.get('src') or '/img/news/cat-%s.jpg' % job['cat'])
    try:
        img = Image.open(io.BytesIO(fetch(src))).convert('RGB')
    except Exception:
        if video:
            raise
        img = Image.open(io.BytesIO(fetch('/img/news/cat-%s.jpg' % job['cat']))).convert('RGB')
    cv = Image.new('RGB', (W, H), COL['bg'])
    d = ImageDraw.Draw(cv)
    ih = round(W * 9 / 16) if (video or not story) else IMG_H  # feed posts: the photo is as tall as a video thumbnail (16:9), so the profile grid is even; a Story news photo is taller
    top = 220 if story and video else 0  # in a Story the thumbnail sits lower, away from Instagram's own header
    px, py = [float(v.rstrip('%')) / 100 for v in (photo.get('pos') or '50% 50%').split()]
    s = max(W / img.width, ih / img.height)
    sw, sh = W / s, ih / s
    x0, y0 = (img.width - sw) * px, (img.height - sh) * py
    cv.paste(img.crop((round(x0), round(y0), round(x0 + sw), round(y0 + sh))).resize((W, ih), Image.LANCZOS), (0, top))
    if photo:  # CC licences ask for the credit next to the picture
        credit = 'AI-generated illustration: BM3 RACING' if photo.get('own') else 'Photo: %s · %s · Wikimedia Commons' % (photo['artist'], photo['lic'])
        f = font(500, 22)
        cw = min(d.textlength(credit, font=f) + 28, W)
        band = Image.new('RGBA', (int(cw), 40), COL['dark'] + (184,))
        cv.paste(band, (0, top + ih - 40), band)
        d.text((14, top + ih - 20), credit, font=f, fill=COL['credit'], anchor='lm')
    y = top + ih + 56
    tag = 'NEW VIDEO' if video else CAT.get(job['cat'], 'NEWS')
    f = font(700, 28)
    tw = d.textlength(tag, font=f) + 40
    d.rounded_rectangle((PAD, y - 26, PAD + tw, y + 26), radius=26, fill=COL['lime'])
    d.text((PAD + 20, y + 1), tag, font=f, fill=COL['dark'], anchor='lm')
    p = (job.get('date') or '').split('-')
    if len(p) == 3:
        d.text((PAD + tw + 24, y + 1), '%d %s %s' % (int(p[2]), MON[int(p[1]) - 1], p[0]), font=font(600, 28), fill=COL['muted'], anchor='lm')
    maxw = W - 2 * PAD
    for size in range(76, 43, -4):  # whole words only, never a cut word; at most 4 lines
        f = font(700, size)
        lines, cur = [], ''
        for w in job['title'].split():
            t2 = (cur + ' ' + w).strip()
            if d.textlength(t2, font=f) <= maxw or not cur:
                cur = t2
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
        if len(lines) <= 4 and all(d.textlength(l, font=f) <= maxw for l in lines):
            break
    lh, ty = round(size * 1.12), y + 52
    for i, l in enumerate(lines[:4]):
        d.text((PAD, ty + i * lh), l, font=f, fill=COL['ink'], anchor='la')
    below = ty + min(len(lines), 4) * lh + 28
    if not story:  # what to do next, under the title
        d.text((PAD, below), 'Watch it now on the BM3 RACING YouTube channel' if video else 'Read the full story at bm3racing.com/news', font=font(500, 34), fill=COL['muted'], anchor='la')
    if story:  # where to see it: the address in a lime box, then "link in bio" (the API cannot add a link sticker)
        addr = 'bm3racing.com/links' if video else 'bm3racing.com/news/' + job['ref']
        by = max(below + 30, H - 470)
        d.text((PAD, by), 'Watch the video' if video else 'Read the full story', font=font(600, 38), fill=COL['muted'], anchor='la')
        f = font(700, 44)
        aw = min(d.textlength(addr, font=f) + 56, maxw)
        d.rounded_rectangle((PAD, by + 64, PAD + aw, by + 152), radius=44, fill=COL['lime'])
        d.text((PAD + 28, by + 109), addr, font=f, fill=COL['dark'], anchor='lm')
        d.text((PAD, by + 180), 'Link in bio @bm3racing', font=font(600, 34), fill=COL['ink'], anchor='la')
    fy = H - (150 if story else 64)  # a Story keeps the bottom clear for Instagram's reply bar
    try:
        logo = Image.open(io.BytesIO(fetch('/img/bm3-logo-clear.png'))).convert('RGBA')
        lw = 260
        logo = logo.resize((lw, round(lw * logo.height / logo.width)), Image.LANCZOS)
        cv.paste(logo, (PAD, round(fy - logo.height / 2)), logo)
    except Exception:
        pass
    d.text((W - PAD, fy), 'bm3racing.com', font=font(600, 30), fill=COL['muted'], anchor='rm')
    out = io.BytesIO()
    cv.save(out, 'JPEG', quality=90)
    return out.getvalue()


def call(path, token, data=None):
    req = urllib.request.Request(SITE + path, data=data, method='POST' if data is not None else 'GET',
                                 headers={'authorization': 'Bearer ' + token, 'user-agent': UA, **({'content-type': 'image/jpeg'} if data else {})})
    try:
        with urllib.request.urlopen(req, timeout=400) as r:  # (a carousel can wait for Instagram for a few minutes)
            return r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')


def sync_videos(token, dry=False):
    """Sends the channel's latest videos (no Shorts) to the site: YouTube refuses the feed to Cloudflare, where the site runs."""
    xml = fetch('https://www.youtube.com/feeds/videos.xml?channel_id=UC_12p8IR5QgqUNb73h3A8sg').decode('utf-8')
    try:
        known = {v['id'] for v in json.loads(fetch('/api/videos'))['videos']}
    except Exception:
        known = set()
    out = []
    for e in xml.split('<entry>')[1:]:
        vid, title, pub = (re.search(p, e).group(1) for p in (r'<yt:videoId>([\w-]{11})<', r'<title>([^<]+)</title>', r'<published>([^<]+)<'))
        if vid not in known:
            c = http.client.HTTPSConnection('www.youtube.com', timeout=30)
            c.request('HEAD', '/shorts/' + vid, headers={'user-agent': UA})
            r = c.getresponse()
            c.close()
            if r.status == 200:
                continue  # a Short; a regular video is redirected to /watch
            if '/watch' not in (r.getheader('location') or ''):
                raise RuntimeError('Shorts check of %s: HTTP %s' % (vid, r.status))  # unsure: keep the saved list
        out.append({'id': vid, 'title': html.unescape(title), 'published': pub})
        if len(out) == 10:
            break
    if dry:
        return log('videos (dry):', [v['id'] for v in out])
    st, body = call('/api/writer/videos', token, json.dumps({'videos': out}).encode())
    if st != 200 or json.loads(body)['changed']:
        log('video list', st, body[:200])


def main():
    dry = '--dry' in sys.argv
    token = (os.environ.get('BM3_WRITER_TOKEN') or open(TOKEN_FILE, encoding='utf-8').read()).strip()
    os.makedirs(LOG_DIR, exist_ok=True)
    try:  # new F1 session classifications become Stories items first (tools/f1_results.py)
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # (found even when Python runs isolated)
        import f1_results
        f1_results.run(token, dry=dry, log=log)
    except Exception as e:
        log('results check failed:', repr(e))
    try:  # before the queue, so a new video is posted in this same run
        sync_videos(token, dry)
    except Exception as e:
        log('video list failed:', repr(e))
    posted = set()  # feed posts made in this run: the site's list can lag ~1 min (KV), so pass 2 must not post them again
    for _ in range(2):  # pass 2 = the Stories frames of the posts made in pass 1
        st, body = call('/api/writer/ig/todo', token)
        if st != 200:
            log('todo failed', st, body[:200])
            return 1
        todo = json.loads(body)['todo']
        if not todo:
            break
        for job in todo:
            if job['fmt'] != 'story' and job['qid'] in posted:
                continue
            try:
                jpg = draw(job)
            except Exception as e:
                log(job['qid'], job['fmt'], 'not drawn:', e)
                continue
            slides = jpg if isinstance(jpg, list) else [jpg]  # a carousel: slides 2..N first, then the post with slide 1
            if dry:
                for n, img in enumerate(slides, 1):
                    p = os.path.join(LOG_DIR, '%s-%s%s.jpg' % (job['qid'], job['fmt'], '-%d' % n if len(slides) > 1 else ''))
                    open(p, 'wb').write(img)
                    log('drawn', p)
                continue
            q = urllib.parse.quote(job['qid'])
            bad = False
            for n, img in enumerate(slides[1:], 2):
                st, body = call('/api/writer/ig/post?qid=%s&fmt=slide&n=%d' % (q, n), token, img)
                if st != 200:
                    log(job['qid'], 'slide', n, st, body[:200])
                    bad = True
                    break
            if bad:
                continue
            extra = '&slides=%d' % len(slides) if len(slides) > 1 else ''
            st, body = call('/api/writer/ig/post?qid=%s&fmt=%s%s' % (q, job['fmt'], extra), token, slides[0])
            log(job['qid'], job['fmt'], st, body[:300])
            if st == 200 and job['fmt'] != 'story':
                posted.add(job['qid'])
        if dry:
            break
        time.sleep(5)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:  # pythonw has no console: the log is the only place an error shows
        log('failed:', repr(e))
        sys.exit(1)
