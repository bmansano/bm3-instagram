"""Queues a Stories frame with each Formula 1 session's classification, read from the official results on formula1.com.

Run at the start of tools/ig_auto.py (every 30 min). The current race weekend is the newest race with a result or the one after it;
each session that has a classification becomes one Instagram-only item (res-f1-<year>-<race id>-<session>), which the site
accepts once (409 after that). Only facts from the official table: position, driver code, team (and its colour), time or gap, laps or points.

  python tools/f1_results.py --dry     print what would be queued, queue nothing
"""
import html, json, os, re, sys, time, urllib.error, urllib.request

SITE = 'https://bm3racing.com'
F1 = 'https://www.formula1.com/en/results/%d/races'
UA = 'Mozilla/5.0 (compatible; bm3-results/1; +https://bm3racing.com)'
SESSIONS = {'practice/1': 'Practice 1', 'practice/2': 'Practice 2', 'practice/3': 'Practice 3', 'sprint-qualifying': 'Sprint Qualifying',
            'sprint-results': 'Sprint', 'qualifying': 'Qualifying', 'race-result': 'Race'}


def get(url):
    req = urllib.request.Request(url, headers={'user-agent': UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode('utf-8', 'replace')


def text(cell):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', cell))).strip()


def table(page):
    """the classification: header names and rows of cells (raw HTML kept for the driver code and team colour)"""
    t = re.search(r'<table.*?</table>', page, re.S)
    if not t:
        return [], []
    heads = [text(h) for h in re.findall(r'<th[^>]*>(.*?)</th>', t.group(0), re.S)]
    rows = [re.findall(r'<td[^>]*>(.*?)</td>', r, re.S) for r in re.findall(r'<tr[^>]*>(.*?)</tr>', t.group(0), re.S)]
    return heads, [r for r in rows if len(r) == len(heads)]


def classification(page, session):
    heads, rows = table(page)
    if not rows:
        return None
    ix = {h.lower(): i for i, h in enumerate(heads)}
    need = ('pos.', 'driver', 'team')
    if any(k not in ix for k in need):
        return None
    if session in ('qualifying', 'sprint-qualifying'):
        qs = [ix[k] for k in ('q3', 'q2', 'q1', 'sq3', 'sq2', 'sq1') if k in ix]
        time_of = lambda r: next((text(r[i]) for i in qs if text(r[i])), '')
        cols, last = ('POS', 'DRIVER', 'TEAM', 'BEST', 'LAPS'), ix.get('laps')
    elif session in ('race-result', 'sprint-results'):
        k = next((k for k in ix if k.startswith('time')), None)
        time_of = lambda r: text(r[ix[k]]) if k else ''
        cols, last = ('POS', 'DRIVER', 'TEAM', 'TIME / GAP', 'PTS'), ix.get('pts.', ix.get('pts'))
    else:
        k = next((k for k in ix if k.startswith('time')), None)
        time_of = lambda r: text(r[ix[k]]) if k else ''
        cols, last = ('POS', 'DRIVER', 'TEAM', 'TIME / GAP', 'LAPS'), ix.get('laps')
    out = []
    for r in rows:
        drv = r[ix['driver']]
        code = re.search(r'md:hidden[^>]*>([A-Z]{3})<', drv)
        colour = re.search(r'background-color:#([0-9a-fA-F]{6})', r[ix['team']] + drv)
        out.append([text(r[ix['pos.']]), code.group(1) if code else text(drv)[-3:].upper(), text(r[ix['team']]), time_of(r),
                    text(r[last]) if last is not None else '', colour.group(1).lower() if colour else ''])
    return cols, out


MON = 'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split()


def current_race(year, today=None):
    """(results id, short name) of the race weekend under way, or that ended yesterday, from the official calendar.
    Race ids are not in calendar order (1308 is Bahrain), so the calendar's dates decide."""
    import datetime
    today = today or datetime.date.today()
    cal = get('https://www.formula1.com/en/racing/%d' % year)
    seen = set()
    for slug in re.findall(r'href="/en/racing/%d/([a-z0-9-]+)"' % year, cal):
        if slug in seen:
            continue
        seen.add(slug)
        i = cal.find('href="/en/racing/%d/%s"' % (year, slug))
        blk = text(cal[i:i + 1500]).replace('Chequered Flag', ' ')
        m = re.search(r'ROUND \d+\s+(.*?)\s+(\d{2})(?:\s+([A-Za-z]{3}))?\s*-\s*(\d{2})\s+([A-Za-z]{3})', blk)
        if not m:
            continue
        name, d0, m0, d1, m1 = m.groups()
        try:
            end = datetime.date(year, MON.index(m1.upper()) + 1, int(d1))
            start = datetime.date(year, MON.index((m0 or m1).upper()) + 1, int(d0))
        except ValueError:
            continue
        if start <= today <= end + datetime.timedelta(days=1):
            rid = re.search(r'/en/results/%d/races/(\d+)/' % year, get('https://www.formula1.com/en/racing/%d/%s' % (year, slug)))
            return (int(rid.group(1)), name.strip()) if rid else None
    return None


def post(token, item):
    req = urllib.request.Request(SITE + '/api/writer/ig/item', data=json.dumps(item).encode('utf-8'), method='POST',
                                 headers={'authorization': 'Bearer ' + token, 'content-type': 'application/json', 'user-agent': 'bm3-results/1'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


STATE = os.path.join(os.environ['BM3_IG_STATE'], 'f1_state.json') if os.environ.get('BM3_IG_STATE') else r'E:\Dev\launch-drafts\news\ig_auto\f1_state.json'  # race of the day, event names, sessions already queued (runs every few minutes)


def event_name(rid, cal_name, page, names):
    """the calendar drops the race name once the weekend is over (only 'Chequered Flag' and the flag stay): use the name seen earlier
    that weekend, else the results page title without the series and sponsor words ('FORMULA 1 ETIHAD AIRWAYS ABU DHABI GRAND PRIX 2026')"""
    if cal_name:
        return cal_name
    if str(rid) in names:
        return names[str(rid)]
    m = re.search(r'<title>\s*FORMULA 1\s+(.*?)\s+GRAND PRIX', page, re.I)
    return m.group(1).title() if m else 'Formula 1'


def run(token, dry=False, log=print, state_path=STATE):
    try:
        st = json.load(open(state_path, encoding='utf-8'))
    except (OSError, ValueError):
        st = {}
    year, today = time.gmtime().tm_year, time.strftime('%Y-%m-%d')
    if st.get('day') != today:  # the calendar is read once a day
        st = {'day': today, 'race': current_race(year), 'names': st.get('names', {}), 'done': st.get('done', [])[-60:]}
    cur = st['race']
    if cur:
        rid, short = cur
        first = get('%s/%d/x/practice/1' % (F1 % year, rid))
        short = event_name(rid, short, first, st['names'])
        st['names'][str(rid)] = short
        event = short + ' Grand Prix'
        links = set(re.findall(r'/en/results/%d/races/%d/[a-z0-9-]+/([a-z0-9/-]+)"' % (year, rid), first))
        for s in reversed([s for s in SESSIONS if s in links]):  # the site puts each new item first, so the earliest session is posted first
            iid = 'f1-%d-%d-%s' % (year, rid, s.replace('/', ''))
            if iid in st['done']:
                continue
            page = first if s == 'practice/1' else get('%s/%d/x/%s' % (F1 % year, rid, s))
            c = classification(page, s)
            if not c or not c[1]:
                continue
            cols, rows = c
            item = {'kind': 'results', 'id': iid, 'cat': 'f1', 'date': time.strftime('%Y-%m-%d'),
                    'title': '%s · %s' % (event, SESSIONS[s]),
                    'text': '%s results, %s. Source: formula1.com.' % (SESSIONS[s], event),
                    'data': {'event': event, 'session': SESSIONS[s], 'cols': list(cols), 'rows': rows, 'source': 'Source: official classification, formula1.com'}}
            if dry:
                log('would queue', item['id'], item['title'], rows[0][:5])
                continue
            code = post(token, item)
            if code == 200:
                log('queued', item['id'])
            elif code != 409:
                log('results', item['id'], 'not queued:', code)
                continue
            st['done'].append(iid)
    if not dry:
        os.makedirs(os.path.dirname(state_path), exist_ok=True)
        with open(state_path, 'w', encoding='utf-8') as f:
            json.dump(st, f)


def _selftest():
    assert text('<span>Max</span> <span class="md:hidden">VER</span>') == 'Max VER'
    page = ('<table><thead><tr><th>Pos.</th><th>No.</th><th>Driver</th><th>Team</th><th>Time / Gap</th><th>Laps</th></tr></thead><tbody>'
            '<tr><td>1</td><td>3</td><td><span class="md:hidden">VER</span></td><td><span style="background-color:#3671c6"></span>Red Bull Racing</td><td>1:26.381</td><td>25</td></tr>'
            '</tbody></table>')
    cols, rows = classification(page, 'practice/1')
    assert rows == [['1', 'VER', 'Red Bull Racing', '1:26.381', '25', '3671c6']], rows
    assert cols[3] == 'TIME / GAP'
    t = '<title>FORMULA 1 ETIHAD AIRWAYS ABU DHABI GRAND PRIX 2026 - RACE RESULT</title>'
    assert event_name(1302, 'Abu Dhabi', t, {}) == 'Abu Dhabi'
    assert event_name(1302, '', t, {'1302': 'Abu Dhabi'}) == 'Abu Dhabi'
    assert event_name(1302, '', t, {}) == 'Etihad Airways Abu Dhabi'


if __name__ == '__main__':
    tok = open(r'E:\Dev\launch-drafts\news\draft-token.txt', encoding='utf-8').read().strip()
    run(tok, dry='--dry' in sys.argv)
