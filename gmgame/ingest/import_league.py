"""Ingest the league markdown into a save folder: public.db (what a GM may see) + private.db (hidden sim data).
Applies owner corrections (BJ Island, team targets), re-attributes BJ's box scores, fills short rosters.
Run: python -m ingest.import_league <league.md> <save_dir>"""
import sys, os, json, sqlite3, re, random, collections
HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, '..', 'tools'))
from parse_league import parse
from engine.names import make_name

PUBLIC = """
CREATE TABLE teams(abbr TEXT PRIMARY KEY, name TEXT, conf TEXT, seed INTEGER, w INTEGER, l INTEGER, ppg REAL, opp_ppg REAL, pace REAL, mov REAL, style TEXT, hue INTEGER, is_user INTEGER DEFAULT 0);
CREATE TABLE players(id TEXT PRIMARY KEY, name TEXT, pos TEXT, team TEXT, games_out INTEGER DEFAULT 0, status TEXT DEFAULT 'rostered');
CREATE TABLE season_stats(player_id TEXT, season TEXT, team TEXT, gp INTEGER, mpg REAL, pts REAL, reb REAL, ast REAL, stl REAL, blk REAL, tov REAL, fg REAL, tp REAL, ft REAL, ts REAL, usg REAL, ortg REAL, drtg REAL, PRIMARY KEY(player_id, season, team));
CREATE TABLE history(season TEXT, kind TEXT, text TEXT);
CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
"""
PRIVATE = """
CREATE TABLE ratings(player_id TEXT PRIMARY KEY, ovr INTEGER);
CREATE TABLE baseline(player_id TEXT PRIMARY KEY, stats_json TEXT);
CREATE TABLE corrections(player_id TEXT, field TEXT, file_value REAL, applied_value REAL, reason TEXT);
CREATE TABLE traits(player_id TEXT, k TEXT, v TEXT);
CREATE TABLE team_baseline(abbr TEXT PRIMARY KEY, file_w INTEGER, file_l INTEGER, file_ppg REAL, file_opp REAL, target_w INTEGER, new_opp REAL);
CREATE TABLE team_profile(abbr TEXT, k TEXT, v TEXT);
CREATE TABLE league_games(id INTEGER PRIMARY KEY, day TEXT, away TEXT, home TEXT, away_score INTEGER, home_score INTEGER);
CREATE TABLE reattribution(game_id INTEGER, player TEXT, pts_before INTEGER, pts_after INTEGER, reb_before INTEGER, reb_after INTEGER, ast_before INTEGER, ast_after INTEGER);
CREATE TABLE fill_log(player_id TEXT, team TEXT, note TEXT);
"""
MONTH_YEAR = {'Oct': 2026, 'Nov': 2026, 'Dec': 2026, 'Jan': 2027, 'Feb': 2027, 'Mar': 2027, 'Apr': 2027}
MONS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
def iso(day):
    _, mon, dd = day.split(); return f"{MONTH_YEAR[mon]}-{MONS.index(mon)+1:02d}-{int(dd):02d}"

# ---------- box-score helpers ----------
def parse_row(s):
    m = re.match(r'^(.+?) (\d+) min(.*)$', s.strip())
    r = dict(name=m.group(1), min=int(m.group(2)), pts=0, reb=0, ast=0, stl=0, blk=0, tov=0, fgm=0, fga=0, tpm=0, tpa=0, ftm=0, fta=0)
    for v, k in re.findall(r'(\d+) (pts|reb|ast|stl|blk|tov)', m.group(3)): r[k] = int(v)
    for key, pat in (('fg', r'FG (\d+)/(\d+)'), ('tp', r'3P (\d+)/(\d+)'), ('ft', r'FT (\d+)/(\d+)')):
        mm = re.search(pat, m.group(3))
        if mm: r[key + 'm'], r[key + 'a'] = int(mm.group(1)), int(mm.group(2))
    return r
def stoch(x, rng): f = int(x); return f + (1 if rng.random() < x - f else 0)

def spread(units, weights, cap_pts, unit_pts, rng, add):
    """Give `units` of one stat to teammates weighted by minutes, capping points added per player."""
    cap = dict(cap_pts)
    for _ in range(units):
        for _ in range(20):
            elig = [n for n in weights if add['pts'][n] + unit_pts <= cap[n]]
            if elig: break
            cap = {n: c + 1 for n, c in cap.items()}
        n = rng.choices(elig, weights=[weights[x] for x in elig])[0]; yield n

def reattribute_game(line, bj, rng, R=18.0 / 32.5, REB_R=7.0 / 7.6, AST_R=6.0 / 4.3):
    rows = [parse_row(x) for x in line.split('; ')]
    by = {r['name']: r for r in rows}
    if bj not in by: return None
    b = by[bj]; mates = [r for r in rows if r['name'] != bj and r['min'] >= 8]
    if len(mates) < 3: return None
    before = {r['name']: (r['pts'], r['reb'], r['ast']) for r in rows}
    w = {r['name']: r['min'] for r in mates}
    add = {'pts': {n: 0 for n in w}}; extra = {n: dict(fgm=0, fga=0, tpm=0, tpa=0, ftm=0, fta=0, reb=0, ast=0) for n in w}
    two_m, two_a = b['fgm'] - b['tpm'], (b['fga'] - b['tpa'])
    n2m, n3m, nfm = stoch(two_m * R, rng), stoch(b['tpm'] * R, rng), stoch(b['ftm'] * R, rng)
    n2a, n3a, nfa = max(n2m, stoch(two_a * R, rng)), max(n3m, stoch(b['tpa'] * R, rng)), max(nfm, stoch(b['fta'] * R, rng))
    lost = dict(m2=two_m - n2m, m3=b['tpm'] - n3m, mf=b['ftm'] - nfm, x2=max(0, (two_a - two_m) - (n2a - n2m)), x3=max(0, (b['tpa'] - b['tpm']) - (n3a - n3m)), xf=max(0, (b['fta'] - b['ftm']) - (nfa - nfm)))
    cap = {n: 8 for n in w}
    for k, pts, fields in (('m3', 3, ('fgm', 'fga', 'tpm', 'tpa')), ('m2', 2, ('fgm', 'fga')), ('mf', 1, ('ftm', 'fta'))):
        for _ in range(lost[k]):
            n = next(spread(1, w, cap, pts, rng, add)); add['pts'][n] += pts
            for f in fields: extra[n][f] += 1
    for k, fields in (('x3', ('fga', 'tpa')), ('x2', ('fga',)), ('xf', ('fta',))):
        for _ in range(lost[k]):
            n = rng.choices(list(w), weights=list(w.values()))[0]
            for f in fields: extra[n][f] += 1
    # rebounds
    nreb = stoch(b['reb'] * REB_R, rng); capr = {n: 2 for n in w}
    for _ in range(b['reb'] - nreb):
        el = [n for n in w if extra[n]['reb'] < capr[n]] or list(w); n = rng.choices(el, weights=[w[x] for x in el])[0]; extra[n]['reb'] += 1
    # assists: BJ gains, teammates lose (team total fixed)
    nast = stoch(b['ast'] * AST_R, rng); gain = nast - b['ast']
    for _ in range(max(0, gain)):
        el = [r['name'] for r in mates if r['ast'] + extra[r['name']]['ast'] > 0 and -extra[r['name']]['ast'] < 3]
        if not el: nast -= 1; continue
        n = rng.choices(el, weights=[by[x]['ast'] + 0.1 for x in el])[0]; extra[n]['ast'] -= 1
    out = []
    for r in rows:
        if r['name'] == bj:
            pts = 2 * n2m + 3 * n3m + 2 * 0 + 3 * 0  # placeholder replaced below
            pts = 2 * n2m + 3 * n3m + nfm
            out.append((bj, b['pts'], pts, b['reb'], nreb, b['ast'], nast))
        elif r['name'] in extra:
            e = extra[r['name']]; dp = 2 * (e['fgm'] - e['tpm']) + 3 * e['tpm'] + e['ftm']
            out.append((r['name'], r['pts'], r['pts'] + dp, r['reb'], r['reb'] + e['reb'], r['ast'], r['ast'] + e['ast']))
        else: out.append((r['name'], r['pts'], r['pts'], r['reb'], r['reb'], r['ast'], r['ast']))
    assert sum(o[1] for o in out) == sum(o[2] for o in out), 'team points not preserved'
    assert sum(o[5] for o in out) == sum(o[6] for o in out), 'team assists not preserved'
    return out

def waterfill(total, weights, caps):
    """Split `total` by weights with per-item caps (water-filling). Returns dict."""
    got = {k: 0.0 for k in weights}; left = total; active = set(weights)
    while left > 1e-9 and active:
        sw = sum(weights[k] for k in active); done = set()
        for k in list(active):
            share = left * weights[k] / sw
            if got[k] + share >= caps[k]: done.add(k)
        if not done:
            for k in active: got[k] += left * weights[k] / sw
            break
        for k in done: left -= caps[k] - got[k]; got[k] = caps[k]; active.discard(k)
    return got

def season_level_bj(players, cfg, file_vals):
    """Move BJ's season-level lost pts/reb (and gained ast) to MEM teammates evenly. Mutates players' dicts."""
    gp = file_vals['gp']; lost_pts = (file_vals['pts'] - cfg['pts']) * gp; lost_reb = (file_vals['reb'] - cfg['reb']) * gp; gain_ast = (cfg['ast'] - file_vals['ast']) * gp
    mates = [p for p in players if p['team'] == 'MEM' and p['name'] != 'BJ Island' and p['gp'] > 0]
    w = {p['name']: p['mpg'] * min(p['gp'], gp) for p in mates}; byn = {p['name']: p for p in mates}
    for stat, tot, cap_pg in (('pts', lost_pts, 2.5), ('reb', lost_reb, 0.6)):
        got = waterfill(tot, w, {n: cap_pg * byn[n]['gp'] for n in w})
        for n, v in got.items(): byn[n][stat] = round(byn[n][stat] + v / byn[n]['gp'], 1)
    wa = {n: byn[n]['ast'] * byn[n]['gp'] for n in w}
    got = waterfill(gain_ast, wa, {n: 0.35 * byn[n]['ast'] * byn[n]['gp'] for n in w})
    for n, v in got.items(): byn[n]['ast'] = round(max(0.0, byn[n]['ast'] - v / byn[n]['gp']), 1)

# ---------- team targets ----------
def adjust_teams(d, cfg):
    st = d['standings']; ab = {v['team']: k for k, v in d['rosters'].items()}
    old = {ab[n]: dict(s) for n, s in st.items()}
    fixed = cfg['wins']; delta_fixed = sum(fixed[a] - old[a]['W'] for a in fixed)
    others = [a for a in old if a not in fixed]
    wts = {a: max(old[a]['W'] - 17, 0.5) for a in others}; sw = sum(wts.values())
    raw = {a: delta_fixed * wts[a] / sw for a in others}; take = {a: int(raw[a]) for a in others}
    rem = delta_fixed - sum(take.values())
    for a in sorted(others, key=lambda a: raw[a] - take[a], reverse=True)[:rem]: take[a] += 1
    new = {}
    for a, s in old.items():
        w = fixed[a] if a in fixed else s['W'] - take[a]
        dmov = (w - s['W']) / 2.7                       # NBA rule of thumb: ~2.7 wins per point of margin
        opp = round(s['OPP'] - dmov + cfg.get('extra_opp_shift', {}).get(a, 0.0), 1)
        new[a] = dict(w=w, l=82 - w, ppg=s['PPG'], opp=opp, mov=round(s['PPG'] - opp, 1), pace=s['pace'], conf=s['conf'], dopp=opp - s['OPP'])
    assert sum(v['w'] for v in new.values()) == sum(v['W'] for v in old.values()), 'wins not zero-sum'
    for conf in ('East', 'West'):
        order = sorted([a for a in new if new[a]['conf'] == conf], key=lambda a: (-new[a]['w'], -new[a]['mov']))
        for i, a in enumerate(order, 1): new[a]['seed'] = i
    return old, new, ab

def hue(abbr): return (sum(ord(c) * (i + 3) for i, c in enumerate(abbr)) * 37) % 360

def run(md, save, seed=2027):
    rng = random.Random(seed); d = parse(md); os.makedirs(save, exist_ok=True)
    for f in ('public.db', 'private.db'):
        p = os.path.join(save, f)
        if os.path.exists(p): os.remove(p)
    pub = sqlite3.connect(os.path.join(save, 'public.db')); pub.executescript(PUBLIC)
    pri = sqlite3.connect(os.path.join(save, 'private.db')); pri.executescript(PRIVATE)
    corr = json.load(open(os.path.join(HERE, 'corrections.json')))['players']; cfg = json.load(open(os.path.join(HERE, 'team_targets.json')))
    old, new, ab = adjust_teams(d, cfg)
    # --- BJ Island: season-level correction + redistribution to teammates
    players = d['players']
    for c in corr:
        bj = next(p for p in players if p['name'] == c['name'] and p['team'] == c['team'])
        file_vals = dict(bj); 
        for fld, val in c['set'].items(): bj[fld] = val
        season_level_bj(players, c['set'], file_vals)
    # team DRtg moves with the corrected opponent points (player offense lines untouched)
    for p in players:
        if p['drtg'] is not None and p['team'] in new: p['drtg'] = round(p['drtg'] + new[p['team']]['dopp'] * 100 / new[p['team']]['pace'], 1)
    # --- per-game box re-attribution (games where BJ has a box line)
    gid = 0; mx = 0
    for g in d['games']:
        gid += 1
        pri.execute('INSERT INTO league_games VALUES(?,?,?,?,?,?)', (gid, iso(g['date']), g['away'], g['home'], g['asc'], g['hsc']))
        if 'MEM' in g['box'] and 'BJ Island ' in g['box']['MEM']:
            res = reattribute_game(g['box']['MEM'], 'BJ Island', rng)
            if res:
                for n, pb, pa, rb, ra, ab_, aa in res:
                    pri.execute('INSERT INTO reattribution VALUES(?,?,?,?,?,?,?,?)', (gid, n, pb, pa, rb, ra, ab_, aa))
    # --- ids, ratings, public rows
    ovr = {(p['name'], k): p['ovr'] for k, v in d['rosters'].items() for p in v['players']}
    taken = {p['name'] for p in players}; n = 0; idx = {}
    S = ('gp','mpg','pts','reb','ast','stl','blk','tov','fg','tp','ft','ts','usg','ortg','drtg')
    for p in players:
        n += 1; pid = f"p{n:04d}"; idx[(p['name'], p['team'])] = pid
        pub.execute('INSERT INTO players(id,name,pos,team,games_out) VALUES(?,?,?,?,?)', (pid, p['name'], p['pos'], p['team'], p['out']))
        pub.execute('INSERT INTO season_stats VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (pid, '2026-27', p['team']) + tuple(p[k] for k in S))
        pri.execute('INSERT INTO ratings VALUES(?,?)', (pid, ovr[(p['name'], p['team'])])); pri.execute('INSERT INTO baseline VALUES(?,?)', (pid, json.dumps({k: p[k] for k in S})))
    for c in corr:
        pid = idx[(c['name'], c['team'])]; bj = next(p for p in players if p['name'] == c['name'])
        for fld in c['set']: pri.execute('INSERT INTO corrections VALUES(?,?,?,?,?)', (pid, fld, None, c['set'][fld], c['reason']))
        for k, v in c['traits'].items(): pri.execute('INSERT INTO traits VALUES(?,?,?)', (pid, k, v))
    # --- fill short rosters to 15 with generated players
    filled = collections.Counter()
    for abbr, ro in d['rosters'].items():
        cnt = len(ro['players'])
        if cnt >= 13: continue
        pc = collections.Counter(p['pos'] for p in ro['players']); low = sorted(p['ovr'] for p in ro['players'])[0]
        for _ in range(15 - cnt):
            pos = min(('PG', 'SG', 'SF', 'PF', 'C'), key=lambda x: (pc[x], rng.random())); pc[pos] += 1
            name = make_name(rng, taken); taken.add(name); n += 1; pid = f"p{n:04d}"
            pub.execute('INSERT INTO players(id,name,pos,team,games_out,status) VALUES(?,?,?,?,?,?)', (pid, name, pos, abbr, 0, 'signed'))
            pri.execute('INSERT INTO ratings VALUES(?,?)', (pid, rng.randint(max(40, low - 14), max(46, low - 3))))
            pri.execute('INSERT INTO fill_log VALUES(?,?,?)', (pid, abbr, 'generated depth to reach 15-man roster')); filled[abbr] += 1
    # --- teams
    for a, s in new.items():
        pub.execute('INSERT INTO teams VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (a, d['rosters'][a]['team'], s['conf'], s['seed'], s['w'], s['l'], s['ppg'], s['opp'], s['pace'], s['mov'], cfg['style'].get(a), hue(a), 1 if a == 'ATL' else 0))
        o = old[a]; pri.execute('INSERT INTO team_baseline VALUES(?,?,?,?,?,?,?)', (a, o['W'], o['L'], o['PPG'], o['OPP'], s['w'], s['opp']))
    for a, kv in cfg['profile_private'].items():
        for k, v in kv.items(): pri.execute('INSERT INTO team_profile VALUES(?,?,?)', (a, k, v))
    # --- history: only series consistent with the corrected seeds are published
    keep = [t for t in d['playoffs'] if t.startswith(('Finals', 'East Conference finals', 'West Conference finals'))]
    for t in keep: pub.execute('INSERT INTO history VALUES(?,?,?)', ('2026-27', 'series', t))
    pub.execute('INSERT INTO history VALUES(?,?,?)', ('2026-27', 'champion', 'Memphis Grizzlies'))
    pub.executemany('INSERT INTO meta VALUES(?,?)', [('user_team', 'ATL'), ('season', '2026-27'), ('phase', 'offseason')])
    pub.commit(); pri.commit(); pub.close(); pri.close()
    return n, filled, new

if __name__ == '__main__':
    n, filled, new = run(sys.argv[1], sys.argv[2]); print('players', n, 'generated', sum(filled.values()), dict(filled))
    for conf in ('East', 'West'):
        print(conf, [(a, v['w']) for a, v in sorted(new.items(), key=lambda x: x[1]['seed']) if v['conf'] == conf][:10])
