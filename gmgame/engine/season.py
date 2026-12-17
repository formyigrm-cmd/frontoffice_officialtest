"""Season loop: schedule, injuries, rest, NBA Cup (groups, QF, SF, final), Play-In, playoffs (2-2-1-1-1, a game every two days). All state lives in the save's DBs, so a run can stop and resume.
Public tables: sched, box, series, cup_groups, injuries, events, seeds, awards. Private: injuries_true."""
import os, json, sqlite3, random, datetime, collections, itertools, zlib
from . import calendar as cal
from .league import load
from .sim import simulate
from .standings import records, rank_conference
from .bios import age_at
ONE = datetime.timedelta(days=1)
STAT_KINDS = ('reg', 'cup_group', 'cup_qf', 'cup_sf', 'playin')           # games whose box scores count toward regular-season player stats
COUNT_KINDS = ('reg', 'cup_group', 'cup_qf', 'cup_sf')                    # games that count toward the team's 82-game record
SCHEMA = """
CREATE TABLE IF NOT EXISTS sched(id INTEGER PRIMARY KEY AUTOINCREMENT, season TEXT, date TEXT, home TEXT, away TEXT, kind TEXT, series TEXT, game_no INTEGER, status TEXT DEFAULT 'scheduled', hs INTEGER, as_ INTEGER, ot INTEGER DEFAULT 0, counts INTEGER DEFAULT 1, neutral INTEGER DEFAULT 0, note TEXT);
CREATE INDEX IF NOT EXISTS ix_sched_date ON sched(season, date);
CREATE TABLE IF NOT EXISTS box(game_id INTEGER, pid TEXT, team TEXT, min REAL, pts INTEGER, fgm INTEGER, fga INTEGER, tpm INTEGER, tpa INTEGER, ftm INTEGER, fta INTEGER, reb INTEGER, orb INTEGER, ast INTEGER, stl INTEGER, blk INTEGER, tov INTEGER, pf INTEGER, pm INTEGER, tf INTEGER);
CREATE INDEX IF NOT EXISTS ix_box_game ON box(game_id); CREATE INDEX IF NOT EXISTS ix_box_pid ON box(pid);
CREATE TABLE IF NOT EXISTS series(season TEXT, id TEXT, round INTEGER, conf TEXT, hi TEXT, lo TEXT, hi_w INTEGER DEFAULT 0, lo_w INTEGER DEFAULT 0, winner TEXT, start TEXT, last TEXT, PRIMARY KEY(season, id));
CREATE TABLE IF NOT EXISTS cup_groups(season TEXT, grp TEXT, abbr TEXT);
CREATE TABLE IF NOT EXISTS injuries(pid TEXT, season TEXT, start TEXT, kind TEXT, status TEXT, est TEXT, active INTEGER);
CREATE TABLE IF NOT EXISTS dnp(game_id INTEGER, pid TEXT, team TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, season TEXT, date TEXT, kind TEXT, team TEXT, pid TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS seeds(season TEXT, conf TEXT, seed INTEGER, team TEXT, w INTEGER, l INTEGER, pre INTEGER);
CREATE TABLE IF NOT EXISTS awards(season TEXT, kind TEXT, pid TEXT, team TEXT, text TEXT);
"""
PRIVATE_SCHEMA = "CREATE TABLE IF NOT EXISTS injuries_true(pid TEXT, season TEXT, start TEXT, kind TEXT, total INTEGER, left INTEGER);"
INJ_KINDS = [(1, 3, ['ankle sprain', 'knee soreness', 'illness', 'back spasms', 'hip contusion', 'calf tightness', 'wrist sprain']), (4, 10, ['hamstring strain', 'ankle sprain', 'knee sprain', 'concussion protocol', 'groin strain', 'shoulder sprain']),
             (11, 30, ['calf strain', 'stress reaction', 'fractured finger', 'MCL sprain', 'abdominal strain']), (31, 70, ['fractured hand', 'meniscus tear', 'high ankle sprain', 'stress fracture', 'torn labrum']), (71, 150, ['torn ACL', 'torn Achilles', 'fractured leg', 'microfracture surgery'])]
def _fmt(d): return d.isoformat()

def injury_duration(rng):
    r = rng.random()
    if r < 0.40: lo, hi, kinds = INJ_KINDS[0][0], 2, INJ_KINDS[0][2]
    elif r < 0.65: lo, hi, kinds = 3, 5, INJ_KINDS[0][2] + INJ_KINDS[1][2]
    elif r < 0.82: lo, hi, kinds = 6, 10, INJ_KINDS[1][2]
    elif r < 0.92: lo, hi, kinds = 11, 25, INJ_KINDS[2][2]
    elif r < 0.97: lo, hi, kinds = 26, 60, INJ_KINDS[3][2]
    else: lo, hi, kinds = 61, 110, INJ_KINDS[4][2]
    return rng.randint(lo, hi), rng.choice(kinds)

def est_text(total, left):
    if total <= 2: return 'day-to-day'
    if left <= 7: return '1-2 weeks'
    if left <= 14: return '2-4 weeks'
    if left <= 30: return '4-8 weeks'
    if left <= 60: return '2-3 months'
    return 'out for the season' if left >= 75 else '3+ months'

class Season:
    def __init__(self, save, year, seed=1, create=True, record=False, feed=False):
        self.save, self.year, self.seed = save, year, seed; self.label = f'{year}-{str(year + 1)[2:]}'; self.dates = cal.Dates(year)
        self.pub = sqlite3.connect(os.path.join(save, 'public.db')); self.pub.row_factory = sqlite3.Row; self.pri = sqlite3.connect(os.path.join(save, 'private.db'))
        self.pub.executescript(SCHEMA); self.pri.executescript(PRIVATE_SCHEMA)
        self.teams, self.meta, _ = load(save); self.conf = {a: m['conf'] for a, m in self.meta.items()}
        start = datetime.date(year, 10, 1); born = dict(self.pub.execute('select id, born from players where born is not null').fetchall()); self.age = {p: age_at(b, start) for p, b in born.items()}
        self.inj = {pid: left for pid, left in self.pri.execute('select pid,left from injuries_true where season=? and left>0', (self.label,))}
        self.last_date = {}; self.flags = {}; self.record = record or feed; self._acc = collections.defaultdict(collections.Counter); self.feed = None
        if self.pub.execute('select count(*) from sched where season=?', (self.label,)).fetchone()[0] == 0:
            if not create: raise RuntimeError('no schedule for season')
            self._create()
        self._load_state()
        if feed:
            from .feedgen import FeedGen; self.feed = FeedGen(self, seed)
        elif record:
            from .feedgen import SCHEMA as FS; self.pub.executescript(FS)

    # ---------------- state ----------------
    def _meta_get(self, k, default=None):
        r = self.pub.execute('select v from meta where k=?', (f'{k}:{self.label}',)).fetchone(); return json.loads(r[0]) if r else default
    def _meta_set(self, k, v): self.pub.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (f'{k}:{self.label}', json.dumps(v))); self.pub.commit()
    def _load_state(self):
        d = self._meta_get('date'); self.date = datetime.date.fromisoformat(d) if d else self.dates.start; self.flags = self._meta_get('flags', {})
        for r in self.pub.execute("select home, away, date from sched where season=? and status='final' order by date", (self.label,)):
            for t in (r['home'], r['away']): self.last_date[t] = datetime.date.fromisoformat(r['date'])
        self.phase = self._meta_get('phase', 'regular')
    def _save_state(self): self._meta_set('date', _fmt(self.date)); self._meta_set('flags', self.flags); self._meta_set('phase', self.phase)
    def _event(self, d, kind, text, team=None, pid=None): self.pub.execute('INSERT INTO events(season,date,kind,team,pid,text) VALUES(?,?,?,?,?,?)', (self.label, _fmt(d), kind, team, pid, text))

    # ---------------- schedule ----------------
    def _create(self):
        prev_w = {a: m['w'] for a, m in self.meta.items()}; mov = {a: m['mov'] for a, m in self.meta.items()}
        s = cal.build(self.conf, prev_w, mov, self.seed, self.year)
        self.pub.executemany('INSERT INTO sched(season,date,home,away,kind,note) VALUES(?,?,?,?,?,?)', [(self.label, _fmt(g['date']), g['home'], g['away'], g['kind'], g['note']) for g in s['games']])
        self.pub.executemany('INSERT INTO cup_groups VALUES(?,?,?)', [(self.label, n, t) for n, ts in s['groups'].items() for t in ts]); self.pub.commit()
        self.phase = 'regular'; self.date = self.dates.start; self.flags = {}; self._save_state()

    def _add_game(self, d, home, away, kind, **kw):
        cur = self.pub.execute('INSERT INTO sched(season,date,home,away,kind,series,game_no,counts,neutral,note) VALUES(?,?,?,?,?,?,?,?,?,?)', (self.label, _fmt(d), home, away, kind, kw.get('series'), kw.get('game_no'), 1 if kind in COUNT_KINDS else 0, kw.get('neutral', 0), kw.get('note', '')))
        return cur.lastrowid

    def _meetings(self):
        c = collections.Counter(); home = collections.Counter()
        for r in self.pub.execute('select home, away from sched where season=? and counts=1', (self.label,)): c[frozenset((r[0], r[1]))] += 1; home[r[0]] += 1
        return c, home
    def _bridge(self, teams, days, rng):
        meet, home = self._meetings(); free = list(teams); rng.shuffle(free); pairs = []
        while free:
            t = free.pop(); o = min(free, key=lambda x: (meet[frozenset((t, x))], rng.random())); free.remove(o); pairs.append((t, o))
        for i, (a, b) in enumerate(pairs):
            h, w = (a, b) if home[a] <= home[b] else (b, a); home[h] += 1; self._add_game(days[i % len(days)] if len(days) > 1 else days[0], h, w, 'reg', note='bridge')

    # ---------------- Cup ----------------
    def _cup_table(self):
        grp = collections.defaultdict(list)
        for r in self.pub.execute('select grp, abbr from cup_groups where season=?', (self.label,)): grp[r[0]].append(r[1])
        games = self.pub.execute("select * from sched where season=? and kind='cup_group' and status='final'", (self.label,)).fetchall(); out = {}
        for g, ts in grp.items():
            rec = {t: collections.Counter() for t in ts}; h2h = collections.Counter()
            for r in games:
                if r['home'] in rec and r['away'] in rec:
                    w, l = (r['home'], r['away']) if r['hs'] > r['as_'] else (r['away'], r['home']); rec[w]['w'] += 1; rec[l]['l'] += 1; h2h[(w, l)] += 1
                    rec[r['home']]['pd'] += r['hs'] - r['as_']; rec[r['away']]['pd'] += r['as_'] - r['hs']; rec[r['home']]['pf'] += r['hs']; rec[r['away']]['pf'] += r['as_']
            prev = {t: self.meta[t]['w'] for t in ts}
            def key(t, grp_=ts):
                tied = [x for x in grp_ if rec[x]['w'] == rec[t]['w']]; hh = sum(h2h[(t, o)] for o in tied if o != t) - sum(h2h[(o, t)] for o in tied if o != t) if len(tied) == 2 else 0
                return (-rec[t]['w'], -hh, -rec[t]['pd'], -rec[t]['pf'], -prev[t], t)
            out[g] = (sorted(ts, key=key), rec)
        return out
    def _cup_create_qf(self, rng):
        table = self._cup_table(); self._event(self.date, 'cup', 'NBA Cup group play is complete. The knockout bracket is set.')
        qf_teams = []
        for conf in ('East', 'West'):
            winners = [(table[f'{conf[0]}{x}'][0][0], table[f'{conf[0]}{x}'][1]) for x in 'ABC']; seconds = [(table[f'{conf[0]}{x}'][0][1], table[f'{conf[0]}{x}'][1]) for x in 'ABC']
            key = lambda tr: (-tr[1][tr[0]]['w'], -tr[1][tr[0]]['pd'], -tr[1][tr[0]]['pf'], tr[0]); seeds = [w[0] for w in sorted(winners, key=key)]; wc = sorted(seconds, key=key)[0][0]; seeds.append(wc)
            d = self.dates.qf[0]
            self._add_game(d, seeds[0], seeds[3], 'cup_qf', series=f'CUP-QF-{conf[0]}1', note=f'{conf} QF'); self._add_game(d, seeds[1], seeds[2], 'cup_qf', series=f'CUP-QF-{conf[0]}2', note=f'{conf} QF'); qf_teams += seeds
        others = [t for t in self.conf if t not in qf_teams]; self._bridge(others, self.dates.qf, rng); self.pub.commit()
    def _winner(self, row): return row['home'] if row['hs'] > row['as_'] else row['away']
    def _cup_create_sf(self, rng):
        sf = []
        for conf in ('E', 'W'):
            ws = [self._winner(self.pub.execute("select * from sched where season=? and series=?", (self.label, f'CUP-QF-{conf}{i}')).fetchone()) for i in (1, 2)]
            self._add_game(self.dates.sf, ws[0], ws[1], 'cup_sf', series=f'CUP-SF-{conf}', neutral=1, note='Las Vegas'); sf += ws
        self._bridge([t for t in self.conf if t not in sf], [self.dates.sf], rng); self.pub.commit()
    def _cup_create_final(self):
        ch = [self._winner(self.pub.execute("select * from sched where season=? and series=?", (self.label, f'CUP-SF-{c}')).fetchone()) for c in ('E', 'W')]
        self._add_game(self.dates.cup_final, ch[0], ch[1], 'cup_final', series='CUP-FINAL', neutral=1, note='Las Vegas'); self.pub.commit()

    # ---------------- regular season end, Play-In, playoffs ----------------
    def _standings(self):
        games = [dict(home=r['home'], away=r['away'], hs=r['hs'], as_=r['as_']) for r in self.pub.execute("select * from sched where season=? and counts=1 and status='final'", (self.label,))]
        rec, h2h = records(games, self.conf); order = {c: rank_conference([t for t in self.conf if self.conf[t] == c], rec, h2h, self.conf, salt=self.label) for c in ('East', 'West')}
        return rec, h2h, order
    def _finish_regular(self):
        rec, h2h, order = self._standings(); self.final_order = order; self.final_rec = rec
        for c, lst in order.items():
            for i, t in enumerate(lst, 1): self.pub.execute('INSERT INTO seeds VALUES(?,?,?,?,?,?,?)', (self.label, c, i, t, rec[t]['w'], rec[t]['l'], i))
        self._event(self.date, 'season', 'The regular season is over. The Play-In field is set.'); self.pub.commit()
    def _seeds(self, conf): return {r[0]: r[1] for r in self.pub.execute('select seed, team from seeds where season=? and conf=?', (self.label, conf))}
    def _create_playin(self):
        for i, conf in enumerate(('East', 'West')):
            s = self._seeds(conf); d = self.dates.playin1[i]
            self._add_game(d, s[7], s[8], 'playin', series=f'PI-{conf[0]}-78', note=f'{conf} 7 vs 8'); self._add_game(d, s[9], s[10], 'playin', series=f'PI-{conf[0]}-910', note=f'{conf} 9 vs 10')
        self.phase = 'playin'; self.pub.commit()
    def _playin_stage2(self):
        for conf in ('East', 'West'):
            g78 = self.pub.execute("select * from sched where season=? and series=?", (self.label, f'PI-{conf[0]}-78')).fetchone(); g910 = self.pub.execute("select * from sched where season=? and series=?", (self.label, f'PI-{conf[0]}-910')).fetchone()
            w78 = self._winner(g78); l78 = g78['away'] if w78 == g78['home'] else g78['home']; w910 = self._winner(g910)
            self.pub.execute('UPDATE seeds SET seed=7 WHERE season=? AND conf=? AND team=?', (self.label, conf, w78)); self._add_game(self.dates.playin2, l78, w910, 'playin', series=f'PI-{conf[0]}-8', note=f'{conf} 8-seed game')
        self.pub.commit()
    def _create_playoffs(self):
        for conf in ('East', 'West'):
            g = self.pub.execute("select * from sched where season=? and series=?", (self.label, f'PI-{conf[0]}-8')).fetchone(); w8 = self._winner(g); l8 = g['away'] if w8 == g['home'] else g['home']
            g910 = self.pub.execute("select * from sched where season=? and series=?", (self.label, f'PI-{conf[0]}-910')).fetchone(); l910 = g910['away'] if self._winner(g910) == g910['home'] else g910['home']
            for team, sd in ((w8, 8), (l8, 9), (l910, 10)): self.pub.execute('UPDATE seeds SET seed=? WHERE season=? AND conf=? AND team=?', (sd, self.label, conf, team))
            s = self._seeds(conf)
            for k, (hi, lo) in enumerate(((1, 8), (4, 5), (3, 6), (2, 7)), 1): self._start_series(f'{conf[0]}1{k}', 1, conf, s[hi], s[lo], self.dates.po_start + datetime.timedelta(days=k % 2))
        self.phase = 'playoffs'; self._event(self.date, 'playoffs', 'The playoff bracket is set.'); self.pub.commit()
    def _better(self, a, b):
        if not hasattr(self, 'final_rec'): _, _, self.final_order = (lambda r: (r[0], r[1], r[2]))(self._standings()); self.final_rec = self._standings()[0]
        ra, rb = self.final_rec[a], self.final_rec[b]; ka = (ra['w'], ra['pf'] - ra['pa']); kb = (rb['w'], rb['pf'] - rb['pa']); return (a, b) if ka >= kb else (b, a)
    def _start_series(self, sid, rnd, conf, t1, t2, start):
        hi, lo = self._better(t1, t2); self.pub.execute('INSERT INTO series(season,id,round,conf,hi,lo,start) VALUES(?,?,?,?,?,?,?)', (self.label, sid, rnd, conf, hi, lo, _fmt(start)))
        self._add_game(start, hi, lo, 'playoff', series=sid, game_no=1)
    def _series_home(self, hi, lo, n): return (hi, lo) if n in (1, 2, 5, 7) else (lo, hi)
    def _after_playoff_game(self, g, winner):
        s = self.pub.execute('select * from series where season=? and id=?', (self.label, g['series'])).fetchone(); hw, lw = s['hi_w'] + (winner == s['hi']), s['lo_w'] + (winner == s['lo'])
        self.pub.execute('UPDATE series SET hi_w=?, lo_w=?, last=? WHERE season=? AND id=?', (hw, lw, g['date'], self.label, g['series'])); d = datetime.date.fromisoformat(g['date'])
        if hw == 4 or lw == 4:
            win = s['hi'] if hw == 4 else s['lo']; lose = s['lo'] if hw == 4 else s['hi']; self.pub.execute('UPDATE series SET winner=? WHERE season=? AND id=?', (win, self.label, g['series']))
            rd = ['', 'first round', 'conference semifinals', 'conference finals', 'NBA Finals'][s['round']]; self._event(d, 'series', f'{win} eliminate {lose} {max(hw, lw)}-{min(hw, lw)} in the {rd}.', team=win)
            self._advance_bracket(s['id'], d)
        else:
            n = hw + lw + 1; h, a = self._series_home(s['hi'], s['lo'], n); self._add_game(d + 2 * ONE, h, a, 'playoff', series=g['series'], game_no=n)
    def _advance_bracket(self, sid, d):
        def done(i): r = self.pub.execute('select * from series where season=? and id=?', (self.label, i)).fetchone(); return r if r and r['winner'] else None
        rnd = int(sid[1]); conf = sid[0]
        if sid == 'F41': self._finish_season(d); return
        if rnd == 1: mate = {'1': '2', '2': '1', '3': '4', '4': '3'}[sid[2]]; mine, other = sid, f'{conf}1{mate}'; nxt = f'{conf}2{1 if sid[2] in "12" else 2}'; rd = 2
        elif rnd == 2: mate = '2' if sid[2] == '1' else '1'; mine, other = sid, f'{conf}2{mate}'; nxt = f'{conf}31'; rd = 3
        else:
            e, w = done('E31'), done('W31')
            if e and w: self._start_series('F41', 4, 'Finals', e['winner'], w['winner'], max(datetime.date.fromisoformat(e['last']), datetime.date.fromisoformat(w['last'])) + 3 * ONE)
            return
        a, b = done(mine), done(other)
        if a and b:
            last = max(datetime.date.fromisoformat(a['last']), datetime.date.fromisoformat(b['last'])); k = int(nxt[2]); self._start_series(nxt, rd, 'East' if conf == 'E' else 'West', a['winner'], b['winner'], last + 2 * ONE + (ONE if k % 2 == 0 else datetime.timedelta(0)))

    # ---------------- playing games ----------------
    def _rest(self, pid, rng, playoffs, nrest):
        a = self.teams  # noqa
    def _prepare(self, abbr, d, kind, rng):
        T = self.teams[abbr]; playoffs = kind in ('playoff', 'playin'); avail, out = [], []
        b2b = self.last_date.get(abbr) == d - ONE; resting = 0; restricted = set()
        for p in T.players:
            if self.inj.get(p.pid, 0) > 0: out.append((p.pid, 'injury')); continue
            age = self.age.get(p.pid, 27); o = p.a['ovr']
            pr = 0.0 if (playoffs or not b2b) else 0.35 if age >= 33 else 0.2 if o >= 90 else 0.13 if o >= 85 else 0.09 if (age >= 30 and o >= 75) else 0.0
            if pr and resting < 2 and rng.random() < pr: out.append((p.pid, 'rest')); resting += 1; continue
            avail.append(p)
        if len(avail) < 8:                                             # emergency: injured players on a minutes restriction
            for pid, why in list(out):
                p = next(x for x in T.players if x.pid == pid)
                if why == 'injury' and len(avail) < 8: avail.append(p); out.remove((pid, why)); restricted.add(pid)
        active = sorted(avail, key=lambda p: -p.t0)
        for i, p in enumerate(active):
            t0 = min(p.t0, 14) if p.pid in restricted else p.t0
            base = t0 if t0 > 0 else (6.0 if len(active) - sum(1 for x in active if x.t0 > 0) and sum(1 for x in active if x.t0 > 0) < 9 and i < 9 else 0.0)
            if playoffs: base *= 1.12 if i < 5 else 1.0 if i < 8 else 0.45
            p.target = base
        tot = sum(p.target for p in active) or 1.0
        for p in active: p.target = min(38.0, p.target * 240.0 / tot)
        return active, out, b2b

    def _play(self, r, rng_seed):
        d = datetime.date.fromisoformat(r['date']); rng = random.Random(rng_seed); H, A = self.teams[r['home']], self.teams[r['away']]
        kind = r['kind']; mode = 'playoffs' if kind in ('playoff', 'playin') else 'rivalry' if cal.is_rivalry(r['home'], r['away']) else None
        ah, oh, bh = self._prepare(r['home'], d, kind, rng); aa, oa, ba = self._prepare(r['away'], d, kind, rng); oh_p, oa_p = H.players, A.players; H.players, A.players = ah, aa
        fat = {p.pid: 0.10 for p in (ah if bh else [])}; fat.update({p.pid: 0.10 for p in (aa if ba else [])})
        ev = [] if self.record else None
        try: box = simulate(H, A, rng, ev=ev, start_fat=fat, neutral=bool(r['neutral']), mode=mode)
        finally: H.players, A.players = oh_p, oa_p
        hs, as_ = box['score'][1], box['score'][0]
        self.pub.execute("UPDATE sched SET status='final', hs=?, as_=?, ot=? WHERE id=?", (hs, as_, box['ot'], r['id']))
        rows = []
        for ti, team in ((0, r['away']), (1, r['home'])):
            for x in box['teams'][ti]: rows.append((r['id'], x['pid'], team, x['min'], x['pts'], x['fgm'], x['fga'], x['tpm'], x['tpa'], x['ftm'], x['fta'], x['reb'], x['orb'], x['ast'], x['stl'], x['blk'], x['tov'], x['pf'], x['pm'], x.get('tf', 0)))
        self.pub.executemany('INSERT INTO box VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', rows)
        self.pub.executemany('INSERT INTO dnp VALUES(?,?,?,?)', [(r['id'], pid, tm, why) for tm, lst in ((r['home'], oh), (r['away'], oa)) for pid, why in lst])
        # injuries: heal one game for those who sat, then roll new ones for those who played
        for pid in [pid for tm in (oh, oa) for pid, why in tm if why == 'injury']: self._heal(pid, d)
        for ti, team in ((0, r['away']), (1, r['home'])):
            for x in box['teams'][ti]:
                age = self.age.get(x['pid'], 27); h = 0.00062 * x['min'] * (1 + 0.035 * (age - 27)) * (0.0 if kind == 'cup_final' else 1.0)
                if rng.random() < max(0.0, h):
                    total, name = injury_duration(rng); self.inj[x['pid']] = total; self.pri.execute('INSERT INTO injuries_true VALUES(?,?,?,?,?,?)', (x['pid'], self.label, _fmt(d), name, total, total))
                    self.pub.execute('INSERT INTO injuries VALUES(?,?,?,?,?,?,?)', (x['pid'], self.label, _fmt(d), name, 'Out' if total > 2 else 'Day-to-day', est_text(total, total), 1)); nm = self.teams[team]
                    self._event(d, 'injury', f"{next(p.a['name'] for p in nm.players if p.pid == x['pid'])} ({team}) is out with {name}. Expected return: {est_text(total, total)}.", team=team, pid=x['pid'])
        for t in (r['home'], r['away']): self.last_date[t] = d
        w = r['home'] if hs > as_ else r['away']
        if kind == 'playoff': self._after_playoff_game(dict(r, date=r['date']), w)
        if self.record:
            self._artifacts(r, box, ev)
            if self.feed: g = dict(r); g.update(hs=hs, as_=as_, ot=box['ot']); self.feed.on_game(g, box, ev)
        return box

    def _artifacts(self, r, box, ev):
        from pubstats import pbp
        from .feedgen import zone_of
        gid = r['id']; phase = 'po' if r['kind'] == 'playoff' else 'cup' if r['kind'] == 'cup_final' else 'reg'; names = {p.pid: p.a['name'] for t in self.teams.values() for p in t.players}
        self.pub.execute('INSERT OR REPLACE INTO game_events VALUES(?,?)', (gid, zlib.compress(json.dumps(ev, separators=(',', ':')).encode(), 6)))
        for m in pbp.moments(ev, names, (r['away'], r['home'])):
            if m['kind'] != 'flow': self.pub.execute('INSERT INTO moments VALUES(?,?,?,?,?)', (gid, m['kind'], m.get('pid'), (r['home'] if m.get('team') == 1 else r['away']) if m.get('team') is not None else None, json.dumps(m)))
        rep = pbp.replay(ev); team_of = {x['pid']: (r['away'] if i == 0 else r['home']) for i, tm in enumerate(box['teams']) for x in tm}
        for pid, sec in rep['secs'].items():
            c = self._acc[('on', phase, pid)]; c['sec'] += sec; c['pf'] += rep['pfor'][pid]; c['pa'] += rep['pagn'][pid]; c['team'] = 0
        for pid, cl in rep['clutch'].items():
            c = self._acc[('cl', phase, pid)]
            for k, v in cl.items(): c[k] += v
        for (ti, pl), c in rep['lineups'].items():
            if c['sec'] >= 30: u = self._acc[('lu', phase, (r['away'] if ti == 0 else r['home'], ','.join(pl)))]; u['sec'] += c['sec']; u['pf'] += c['pf']; u['pa'] += c['pa']
        for q, t, kind, ti, pid, pl in ev:
            if kind == 'fg': z = self._acc[('zn', phase, (pid, zone_of(pl[0], pl[2])))]; z['fga'] += 1; z['fgm'] += int(pl[1])
        self._team_of = getattr(self, '_team_of', {}); self._team_of.update(team_of)
    def _flush_acc(self):
        L = self.label
        for (kind, phase, key), c in self._acc.items():
            if kind == 'on': self.pub.execute('INSERT INTO oncourt_season VALUES(?,?,?,?,?,?,?) ON CONFLICT(season,phase,pid) DO UPDATE SET sec=sec+excluded.sec, pf=pf+excluded.pf, pa=pa+excluded.pa', (L, phase, key, self._team_of.get(key, ''), c['sec'], c['pf'], c['pa']))
            elif kind == 'cl': self.pub.execute('INSERT INTO clutch_season VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(season,phase,pid) DO UPDATE SET sec=sec+excluded.sec, pts=pts+excluded.pts, fgm=fgm+excluded.fgm, fga=fga+excluded.fga, tpm=tpm+excluded.tpm, tpa=tpa+excluded.tpa, ftm=ftm+excluded.ftm, fta=fta+excluded.fta, reb=reb+excluded.reb, ast=ast+excluded.ast, stl=stl+excluded.stl, blk=blk+excluded.blk, tov=tov+excluded.tov', (L, phase, key, c['sec'], c['pts'], c['fgm'], c['fga'], c['tpm'], c['tpa'], c['ftm'], c['fta'], c['reb'], c['ast'], c['stl'], c['blk'], c['tov']))
            elif kind == 'lu': self.pub.execute('INSERT INTO lineup_season VALUES(?,?,?,?,?,?,?) ON CONFLICT(season,phase,team,players) DO UPDATE SET sec=sec+excluded.sec, pf=pf+excluded.pf, pa=pa+excluded.pa', (L, phase, key[0], key[1], c['sec'], c['pf'], c['pa']))
            elif kind == 'zn': self.pub.execute('INSERT INTO shot_zones VALUES(?,?,?,?,?,?) ON CONFLICT(season,phase,pid,zone) DO UPDATE SET fga=fga+excluded.fga, fgm=fgm+excluded.fgm', (L, phase, key[0], key[1], c['fga'], c['fgm']))
        self._acc.clear()
    def _heal(self, pid, d):
        left = self.inj.get(pid, 0) - 1
        if left <= 0:
            self.inj.pop(pid, None); self.pri.execute('UPDATE injuries_true SET left=0 WHERE pid=? AND season=? AND left>0', (pid, self.label)); self.pub.execute('UPDATE injuries SET active=0, status="Cleared" WHERE pid=? AND season=? AND active=1', (pid, self.label))
        else:
            self.inj[pid] = left; self.pri.execute('UPDATE injuries_true SET left=? WHERE pid=? AND season=? AND left>0', (left, pid, self.label))
            self.pub.execute('UPDATE injuries SET est=? WHERE pid=? AND season=? AND active=1', (est_text(left + 1, left), pid, self.label))

    # ---------------- day loop ----------------
    def _pre_day(self, d, rng):
        f = self.flags; D = self.dates
        if not f.get('cup_qf') and d > D.cup_nights[-1]: f['cup_qf'] = 1; self._cup_create_qf(rng)
        if f.get('cup_qf') and not f.get('cup_sf') and d > D.qf[-1]: f['cup_sf'] = 1; self._cup_create_sf(rng)
        if f.get('cup_sf') and not f.get('cup_final') and d > D.sf: f['cup_final'] = 1; self._cup_create_final()
        if not f.get('reg_done') and d > D.reg_end: f['reg_done'] = 1; self._finish_regular(); self._create_playin()
        if f.get('reg_done') and not f.get('pi2') and d > D.playin1[1]: f['pi2'] = 1; self._playin_stage2()
        if f.get('pi2') and not f.get('po') and d > D.playin2: f['po'] = 1; self._create_playoffs()
    def advance_day(self):
        if self.phase == 'done': return 0
        d = self.date; rng = random.Random(self.seed * 7919 + d.toordinal()); self._pre_day(d, rng)
        rows = self.pub.execute("select * from sched where season=? and date=? and status='scheduled' order by id", (self.label, _fmt(d))).fetchall(); n = 0
        for r in rows:
            self._play(r, self.seed * 1000003 + r['id']); n += 1
            if r['kind'] == 'cup_final': self._cup_finish(d)
        if self.record: self._flush_acc()
        if self.feed: self.feed.on_day_end(d)
        if self.phase == 'done': self.pub.commit(); self.pri.commit(); self._save_state(); return n
        self.date = d + ONE; self.pub.commit(); self.pri.commit(); self._save_state(); return n
    def run(self, until=None, progress=None):
        while self.phase != 'done' and (until is None or self.date <= until):
            self.advance_day()
            if progress and self.date.day == 1: progress(self.date)
        return self.phase

    # ---------------- end of cup / season ----------------
    def _cup_finish(self, d):
        g = self.pub.execute("select * from sched where season=? and kind='cup_final'", (self.label,)).fetchone(); champ = self._winner(g); loser = g['away'] if champ == g['home'] else g['home']
        rows = self.pub.execute("select b.pid, b.team, count(*) gp, sum(pts+1.2*reb+1.5*ast+3*stl+3*blk-2*tov-0.7*(fga-fgm)) sc from box b join sched s on s.id=b.game_id where s.season=? and s.kind in ('cup_group','cup_qf','cup_sf','cup_final') group by b.pid, b.team having gp>=3", (self.label,)).fetchall()
        score = {r['pid']: (r['sc'] / r['gp']) * (1.12 if r['team'] == champ else 1.0) for r in rows}; team = {r['pid']: r['team'] for r in rows}; mvp = max((p for p in score if team[p] == champ), key=lambda p: score[p])
        best = sorted(score, key=lambda p: -score[p]); allt = [mvp] + [p for p in best if p != mvp][:4]; name = lambda p: next(x.a['name'] for t in self.teams.values() for x in t.players if x.pid == p)
        self.pub.execute('INSERT INTO awards VALUES(?,?,?,?,?)', (self.label, 'cup_mvp', mvp, team[mvp], f'{name(mvp)} is the NBA Cup MVP.'))
        for p in allt: self.pub.execute('INSERT INTO awards VALUES(?,?,?,?,?)', (self.label, 'cup_all_tournament', p, team[p], f'{name(p)} named to the All-Tournament Team.'))
        self._event(d, 'cup', f'{champ} win the NBA Cup, beating {loser}. {name(mvp)} is Cup MVP.', team=champ, pid=mvp)
    def _finish_season(self, d):
        f = self.pub.execute("select * from series where season=? and id='F41'", (self.label,)).fetchone(); champ = f['winner']
        self.pub.execute('INSERT INTO history VALUES(?,?,?)', (self.label, 'champion', self.meta[champ]['name'])); self._event(d, 'champion', f'{self.meta[champ]["name"]} win the {self.label} NBA championship.', team=champ)
        self.phase = 'done'; self.pub.commit()
    # ---------------- aggregates (used by offseason.record_season and audits) ----------------
    def totals(self):
        tot = collections.defaultdict(collections.Counter); ttot = collections.defaultdict(collections.Counter); ph = ','.join('?' * len(STAT_KINDS))
        for r in self.pub.execute(f"select b.*, 1 gp from box b join sched s on s.id=b.game_id where s.season=? and s.kind in ({ph})", (self.label,) + STAT_KINDS):
            c = tot[r['pid']]; c['gp'] += 1
            for k in ('min', 'pts', 'fgm', 'fga', 'tpm', 'tpa', 'ftm', 'fta', 'reb', 'orb', 'ast', 'stl', 'blk', 'tov', 'pf'): c[k] += r[k]
            t = ttot[r['team']]
            for k in ('fga', 'fta', 'tov', 'fgm', 'tpm', 'tpa', 'ftm', 'ast', 'reb', 'orb', 'stl', 'blk', 'pf'): t[k] += r[k]
        pc = ','.join('?' * len(COUNT_KINDS))
        for r in self.pub.execute(f"select * from sched where season=? and kind in ({pc}) and status='final'", (self.label,) + COUNT_KINDS):
            for t, own, opp in ((r['home'], r['hs'], r['as_']), (r['away'], r['as_'], r['hs'])): c = ttot[t]; c['g'] += 1; c['w'] += own > opp; c['pfor'] += own; c['pa'] += opp; c['ot'] += r['ot'] > 0
        return tot, ttot
