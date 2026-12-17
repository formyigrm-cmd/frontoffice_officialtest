"""Offseason roll: age everyone, progress/regress, retire, run the lottery and draft, fill rosters, decay team chemistry bonuses.
Also records a finished season's per-game lines. Works directly on a save folder (public.db + private.db)."""
import os, json, sqlite3, random, datetime, collections
from .bios import age_at, make_pot, make_traits
from .progression import yearly_delta, apply, retire_prob, leaves_league_prob
from .draftgen import generate_class, lottery
from .attrs import derive, synthetic_baseline, clip
from .names import make_name

TEMPLATE = [35, 33, 31, 29, 27, 23, 19, 15, 11, 7, 4, 2, 1, 0, 0, 0, 0, 0]

def _conn(save): return sqlite3.connect(os.path.join(save, 'public.db')), sqlite3.connect(os.path.join(save, 'private.db'))

def value(ovr, pot, age): return ovr + (0.35 * max(0, pot - ovr) if age <= 24 else 0) - (0.5 * max(0, age - 33))

def assign_minutes(players):
    """players: list of dicts with ovr,pot,age,target_min(prev). Coach rotation: rank-based template blended with previous role for continuity."""
    order = sorted(players, key=lambda p: -value(p['ovr'], p['pot'], p['age']))
    for i, p in enumerate(order):
        tpl = TEMPLATE[i] if i < len(TEMPLATE) else 0
        p['target_min'] = tpl if not p.get('prev_target') else 0.55 * tpl + 0.45 * p['prev_target']
    tot = sum(p['target_min'] for p in players) or 1
    for p in players: p['target_min'] = min(38.0, p['target_min'] * 240.0 / tot)

def record_season(save, season, tot, team_tot, meta):
    pub, _ = _conn(save)
    pub.execute("CREATE TABLE IF NOT EXISTS team_seasons(season TEXT, abbr TEXT, conf TEXT, w INTEGER, l INTEGER, ppg REAL, opp REAL, pace REAL, seed INTEGER, PRIMARY KEY(season, abbr))")
    teamof = dict(pub.execute('select id, team from players'))
    for pid, c in tot.items():
        g = c['gp']; tm = teamof[pid]; t = team_tot[tm]; tg = t['g']
        fga, fta, tov, mins = c['fga'], c['fta'], c['tov'], c['min']
        ts = 100 * c['pts'] / (2 * (fga + 0.44 * fta)) if (fga + fta) else None
        usg = 100 * ((fga + 0.44 * fta + tov) * (tg * 240.0 / 5)) / (mins * (t['fga'] + 0.44 * t['fta'] + t['tov'])) if mins else None
        pub.execute('INSERT OR REPLACE INTO season_stats VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (pid, season, tm, g, round(mins / g, 1), round(c['pts'] / g, 1), round(c['reb'] / g, 1), round(c['ast'] / g, 1), round(c['stl'] / g, 1), round(c['blk'] / g, 1), round(c['tov'] / g, 1),
            round(100 * c['fgm'] / fga, 1) if fga else None, round(100 * c['tpm'] / c['tpa'], 1) if c['tpa'] else None, round(100 * c['ftm'] / fta, 1) if fta else None, round(ts, 1) if ts else None, round(usg, 1) if usg else None, None, None))
    order = {}
    for conf in ('East', 'West'):
        for i, a in enumerate(sorted([a for a in team_tot if meta[a]['conf'] == conf], key=lambda a: (-team_tot[a]['w'], -(team_tot[a]['pfor'] - team_tot[a]['pa']))), 1): order[a] = i
    for a, t in team_tot.items():
        pub.execute('INSERT OR REPLACE INTO team_seasons VALUES(?,?,?,?,?,?,?,?,?)', (season, a, meta[a]['conf'], t['w'], t['g'] - t['w'], round(t['pfor'] / t['g'], 1), round(t['pa'] / t['g'], 1), meta[a]['pace'], order[a]))
        pub.execute('UPDATE teams SET w=?, l=?, ppg=?, opp_ppg=?, mov=?, seed=? WHERE abbr=?', (t['w'], t['g'] - t['w'], round(t['pfor'] / t['g'], 1), round(t['pa'] / t['g'], 1), round((t['pfor'] - t['pa']) / t['g'], 1), order[a], a))
    pub.execute("UPDATE meta SET v=? WHERE k='season'", (season,)); pub.commit()

def roll(save, next_season_year, standings, rng, playoff_teams=None, po_wins=None, market=None):
    """standings: {abbr: (w, l)} for the season just played. next_season_year: e.g. 2027 for the 2027-28 season."""
    pub, pri = _conn(save); start = datetime.date(next_season_year, 10, 1); summary = collections.defaultdict(list)
    rows = pub.execute("select id,name,pos,team,born,exp,status from players where team != 'RET'").fetchall()
    ovr = dict(pri.execute('select player_id, ovr from ratings')); pot = dict(pri.execute('select player_id, pot from potential'))
    attrs = {pid: json.loads(j) for pid, j in pri.execute('select player_id, attrs from player_attrs')}
    taken = {r[0] for r in pub.execute('select name from players')}; nxt = max(int(r[0][1:]) for r in pub.execute('select id from players')) + 1
    active = {}
    for pid, name, pos, team, born, exp, status in rows:
        age_new = age_at(born, start); age_old = age_new - 1; a = attrs[pid]
        d = yearly_delta(age_old, ovr[pid], pot[pid], rng); o_new = int(round(clip(ovr[pid] + d, 25, 99)))
        apply(a, o_new - ovr[pid], age_old, rng); ovr[pid] = o_new; a['ovr'] = o_new
        pot[pid] = o_new if age_new >= 27 else max(o_new, pot[pid] - (1 if d < -1 else 0))
        pub.execute('UPDATE players SET exp=?, pos=?, status=CASE WHEN status="rookie" THEN "rostered" ELSE status END WHERE id=?', (exp + 1, a['pos'], pid))
        if rng.random() < retire_prob(age_new, o_new):
            pub.execute("UPDATE players SET team='RET', status='retired' WHERE id=?", (pid,)); summary['retired'].append((name, age_new, o_new)); continue
        active[pid] = dict(pid=pid, name=name, team=team, age=age_new, ovr=o_new, pot=pot[pid], prev_target=a.get('target_min', 0))
    # --- who is cut / leaves: per team rank by value, drop low-end leavers
    byteam = collections.defaultdict(list)
    for p in active.values(): byteam[p['team']].append(p)
    for t, lst in byteam.items():
        lst.sort(key=lambda p: -value(p['ovr'], p['pot'], p['age']))
        for rank, p in enumerate(lst, 1):
            if t != 'FA' and rng.random() < leaves_league_prob(p['age'], p['ovr'], rank):
                pub.execute("UPDATE players SET team='RET', status='left league' WHERE id=?", (p['pid'],)); active.pop(p['pid']); summary['left'].append(p['name'])
    # --- draft
    cls, flags = generate_class(rng, next_season_year, taken); summary['class_flags'] = flags
    if playoff_teams:                                                                        # lottery = the 14 teams outside the playoffs; others slot by playoff finish, then record
        non = sorted([a for a in standings if a not in playoff_teams], key=lambda a: (standings[a][0], rng.random())); po = sorted(playoff_teams, key=lambda a: ((po_wins or {}).get(a, 0), standings[a][0], rng.random()))
        ranked = non + po; lotto, rest = non, po
    else:
        ranked = sorted(standings, key=lambda a: (standings[a][0], rng.random())); lotto, rest = ranked[:14], ranked[14:]
    order1 = lottery(rng, lotto) + rest; order2 = ranked
    for rnd_i, order in enumerate((order1, order2)):
        for i, team in enumerate(order):
            pr = cls[rnd_i * 30 + i]; pid = f'p{nxt:04d}'; nxt += 1
            pub.execute('INSERT INTO players(id,name,pos,team,games_out,status,born,ht,wt,exp) VALUES(?,?,?,?,?,?,?,?,?,?)', (pid, pr['name'], pr['pos'], team, 0, 'rookie', pr['born'], pr['ht'], pr['wt'], 0))
            pri.execute('INSERT INTO ratings VALUES(?,?)', (pid, pr['ovr_now'])); pot[pid] = pr['pot']; pri.execute('INSERT INTO potential VALUES(?,?)', (pid, pr['pot']))
            a = derive(pid, pr['pos'], pr['ovr_now'], synthetic_baseline(pr['pos'], pr['ovr_now'], rng), 100.0); a['def_imp'] = clip(-1.0 + 0.045 * (pr['ovr_now'] - 40), -2, 2); a['ovr'] = pr['ovr_now']; a['target_min'] = 0
            attrs[pid] = a; ovr[pid] = pr['ovr_now']
            for k, v in make_traits(rng).items(): pri.execute('INSERT INTO personality VALUES(?,?,?)', (pid, k, v))
            active[pid] = dict(pid=pid, name=pr['name'], team=team, age=pr['age'], ovr=pr['ovr_now'], pot=pr['pot'], prev_target=0)
            summary['draft'].append((rnd_i * 30 + i + 1, team, pr['name'], pr['pos'], pr['age'], pr['ovr_now'], pr['pot'], pr['hype'], pr['truth_generational']))
    for pr in cls[60:85]:                                                                 # undrafted free agents
        pid = f'p{nxt:04d}'; nxt += 1; pub.execute('INSERT INTO players(id,name,pos,team,games_out,status,born,ht,wt,exp) VALUES(?,?,?,?,?,?,?,?,?,?)', (pid, pr['name'], pr['pos'], 'FA', 0, 'undrafted', pr['born'], pr['ht'], pr['wt'], 0))
        pri.execute('INSERT INTO ratings VALUES(?,?)', (pid, pr['ovr_now'])); pri.execute('INSERT INTO potential VALUES(?,?)', (pid, pr['pot']))
        a = derive(pid, pr['pos'], pr['ovr_now'], synthetic_baseline(pr['pos'], pr['ovr_now'], rng), 100.0); a['def_imp'] = clip(-1.0 + 0.045 * (pr['ovr_now'] - 40), -2, 2); a['ovr'] = pr['ovr_now']; a['target_min'] = 0
        attrs[pid] = a; ovr[pid] = pr['ovr_now']; active[pid] = dict(pid=pid, name=pr['name'], team='FA', age=pr['age'], ovr=pr['ovr_now'], pot=pr['pot'], prev_target=0)
    # --- rosters: either the contract-aware market decides, or (legacy) trim to 15 and fill from the free-agent pool by best value
    byteam = collections.defaultdict(list)
    for p in active.values(): byteam[p['team']].append(p)
    pool = byteam.get('FA', [])
    if market is not None:
        for t in standings: byteam.setdefault(t, [])
        market(pub, pri, active, byteam, pool, summary, rng, next_season_year)
        for pid, a in active.items(): pub.execute("UPDATE players SET team=?, status=CASE WHEN status='undrafted' AND ?!='FA' THEN 'signed' ELSE status END WHERE id=?", (a['team'], a['team'], pid))
        for p in pool[120:]: pub.execute("UPDATE players SET team='RET', status='left league' WHERE id=?", (p['pid'],)); active.pop(p['pid'], None)
    else:
        pool = sorted(pool, key=lambda p: -value(p['ovr'], p['pot'], p['age']))
        for t in standings:
            lst = sorted(byteam.get(t, []), key=lambda p: -value(p['ovr'], p['pot'], p['age']))
            while len(lst) > 15:
                cut = lst.pop(); cut['team'] = 'FA'; pool.append(cut); pub.execute("UPDATE players SET team='FA' WHERE id=?", (cut['pid'],))
            while len(lst) < 15 and pool:
                pool.sort(key=lambda p: -value(p['ovr'], p['pot'], p['age'])); sgn = pool.pop(0); sgn['team'] = t; lst.append(sgn)
                pub.execute("UPDATE players SET team=?, status=CASE WHEN status='undrafted' THEN 'signed' ELSE status END WHERE id=?", (t, sgn['pid']))
            byteam[t] = lst; summary['signed_fill'].append(t)
        for p in pool[120:]: pub.execute("UPDATE players SET team='RET', status='left league' WHERE id=?", (p['pid'],)); active.pop(p['pid'], None)
    # --- coach rotations, team chemistry bonus decays toward zero
    for t, lst in byteam.items():
        if t == 'FA': continue
        for p in lst: attrs[p['pid']]['age'] = p['age']
        assign_minutes(lst)
        for p in lst: attrs[p['pid']]['target_min'] = p['target_min']
    for pid, o in ovr.items(): pri.execute('INSERT OR REPLACE INTO ratings VALUES(?,?)', (pid, o))
    for pid, pt in pot.items(): pri.execute('INSERT OR REPLACE INTO potential VALUES(?,?)', (pid, pt))
    for pid, a in attrs.items(): pri.execute('INSERT OR REPLACE INTO player_attrs VALUES(?,?)', (pid, json.dumps({k: v for k, v in a.items() if k not in ('name', 'team')})))
    if pri.execute("select 1 from sqlite_master where name='team_adj'").fetchone(): pri.execute('UPDATE team_adj SET off=off*0.75, def=def*0.75')
    pub.commit(); pri.commit(); return summary
