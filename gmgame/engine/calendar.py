"""NBA-style schedule generation: 82 games, divisions, NBA Cup groups, back-to-back limits, arena sharing, special dates.
Output: list of dict(date, home, away, kind, note). Cup knockout and bridge games are added later by the season loop (they depend on results)."""
import datetime, random, collections, itertools
D = datetime.date
DIVISIONS = {'Atlantic': ['BOS', 'BKN', 'NYK', 'PHI', 'TOR'], 'Central': ['CHI', 'CLE', 'DET', 'IND', 'MIL'], 'Southeast': ['ATL', 'CHA', 'MIA', 'ORL', 'WAS'],
             'Northwest': ['DEN', 'MIN', 'OKC', 'POR', 'UTA'], 'Pacific': ['GSW', 'LAC', 'LAL', 'PHX', 'SAC'], 'Southwest': ['DAL', 'HOU', 'MEM', 'NOP', 'SAS']}
DIV_OF = {t: d for d, ts in DIVISIONS.items() for t in ts}
CONF_DIVS = {'East': ['Atlantic', 'Central', 'Southeast'], 'West': ['Northwest', 'Pacific', 'Southwest']}
RIVALS_EXTRA = {frozenset(p) for p in [('LAL', 'BOS'), ('LAL', 'LAC'), ('NYK', 'BKN'), ('GSW', 'LAL'), ('NYK', 'MIA'), ('CHI', 'DET'), ('DAL', 'HOU'), ('PHI', 'BOS'), ('DEN', 'LAL'), ('MIA', 'BOS')]}
SHARED_ARENA = {'LAL', 'LAC'}
def is_rivalry(a, b): return DIV_OF[a] == DIV_OF[b] or frozenset((a, b)) in RIVALS_EXTRA

class Dates:
    """All hard-coded calendar anchors for one season, keyed by the year the season starts."""
    def __init__(self, y):
        self.start = self._first_tue(y, 10, 19); self.reg_end = D(y + 1, 4, 9)
        self.cup_nights = [D(y, 11, 2), D(y, 11, 5), D(y, 11, 9), D(y, 11, 12), D(y, 11, 16)]
        self.qf = [D(y, 11, 30)]; self.sf = D(y, 12, 9); self.cup_final = D(y, 12, 11)
        self.christmas = D(y, 12, 25); self.no_games = {D(y, 12, 24)}
        self.asb = [D(y + 1, 2, 17) + datetime.timedelta(days=i) for i in range(7)]
        self.playin1 = [D(y + 1, 4, 12), D(y + 1, 4, 13)]; self.playin2 = D(y + 1, 4, 14); self.po_start = D(y + 1, 4, 15)
    @staticmethod
    def _first_tue(y, m, d):
        x = D(y, m, d)
        while x.weekday() != 1: x += datetime.timedelta(days=1)
        return x
    def reserved(self): return set(self.cup_nights) | set(self.qf) | {self.sf, self.cup_final, self.christmas} | self.no_games | set(self.asb)

def _four_regular(nodes, forbid, rng, tries=4000):
    for _ in range(tries):
        deg = collections.Counter(); edges = set(); pairs = [(a, b) for a, b in itertools.combinations(nodes, 2) if frozenset((a, b)) not in forbid]; rng.shuffle(pairs)
        for a, b in pairs:
            if deg[a] < 4 and deg[b] < 4: edges.add((a, b)); deg[a] += 1; deg[b] += 1
        if all(deg[n] == 4 for n in nodes): return edges
    raise RuntimeError('could not build 4-regular graph')

def _euler_orient(edges, nodes):
    adj = collections.defaultdict(list)
    for i, (a, b) in enumerate(edges): adj[a].append((b, i)); adj[b].append((a, i))
    used = set(); out = []
    for start in nodes:
        if not any(i not in used for _, i in adj[start]): continue
        stack = [(start, None, None)]; circuit = []
        while stack:
            v, frm, ei = stack[-1]
            while adj[v] and adj[v][-1][1] in used: adj[v].pop()
            if adj[v]:
                w, i = adj[v].pop(); used.add(i); stack.append((w, v, i))
            else:
                stack.pop()
                if frm is not None: circuit.append((frm, v))
        out += circuit[::-1]
    return out                                                 # directed edges: tail hosts two of the three games

def matchups(teams_conf, rng):
    """Return the full 82-game matchup list [(home, away)] before Cup designation. teams_conf: {abbr: conf}."""
    games = []; teams = sorted(teams_conf); conf = {c: [t for t in teams if teams_conf[t] == c] for c in ('East', 'West')}
    for c, ts in conf.items():
        forbid = {frozenset(p) for d in CONF_DIVS[c] for p in itertools.combinations(DIVISIONS[d], 2)}
        e3 = _four_regular(ts, forbid, rng); oriented = _euler_orient(sorted(e3), ts)
        three = {frozenset(e) for e in e3}
        for a, b in itertools.combinations(ts, 2):
            k = frozenset((a, b))
            if DIV_OF[a] == DIV_OF[b] or k not in three: games += [(a, b), (a, b), (b, a), (b, a)]
        for h, o in oriented: games += [(h, o), (h, o), (o, h)]
    for a in conf['East']:
        for b in conf['West']: games += [(a, b), (b, a)]
    return games

def cup_groups(teams_conf, prev_w, rng):
    """Pots of three by last season's record; each group takes one team per pot. Returns {group_name: [teams]}."""
    groups = {}
    for conf in ('East', 'West'):
        ranked = sorted([t for t in teams_conf if teams_conf[t] == conf], key=lambda t: (-prev_w.get(t, 41), rng.random()))
        pots = [ranked[i:i + 3] for i in range(0, 15, 3)]
        for p in pots: rng.shuffle(p)
        for g in range(3): groups[f'{conf[0]}{"ABC"[g]}'] = [pots[k][g] for k in range(5)]
    return groups

def designate_cup(groups, pool, rng, dates):
    """Take one regular matchup per group pair (balanced 2H/2A via Euler orientation) and give it a Cup night.
    Each group's five rounds are mapped to the five Cup nights in a random order, re-drawn until the two LA teams never host on the same night."""
    pool = list(pool); plan = []
    for name, ts in groups.items():
        orient = _euler_orient(list(itertools.combinations(ts, 2)), ts); assert len(orient) == 10
        rounds = {r: [frozenset((ts[(r + i) % 5], ts[(r - i) % 5])) for i in (1, 2)] for r in range(5)}
        for h, a in orient:
            r = next(r for r, prs in rounds.items() if frozenset((h, a)) in prs); pool.remove((h, a)); plan.append((name, r, h, a))
    for _ in range(400):
        perm = {name: rng.sample(range(5), 5) for name in groups}; host = collections.defaultdict(set); ok = True
        for name, r, h, a in plan:
            n = perm[name][r]
            if h in SHARED_ARENA:
                if n in host['arena']: ok = False; break
                host['arena'].add(n)
        if ok: break
    else: raise RuntimeError('cup arena conflict')
    return [dict(date=dates.cup_nights[perm[name][r]], home=h, away=a, kind='cup_group', note=name) for name, r, h, a in plan], pool

def reserve_bridge(pool, teams, rng):
    """Remove two games per team (each game removed covers two teams) so Cup knockout / bridge games can fill them."""
    for rnd in range(2):
        for _ in range(500):
            free = list(teams); rng.shuffle(free); taken = []; ok = True; avail = list(pool)
            while free:
                t = free.pop()
                opp = [g for g in avail if (g[0] == t and g[1] in free) or (g[1] == t and g[0] in free)]
                if not opp: ok = False; break
                g = rng.choice(opp); taken.append(g); avail.remove(g); free.remove(g[0] if g[1] == t else g[1])
            if ok: break
        else: raise RuntimeError('bridge matching failed')
        for g in taken: pool.remove(g)
    return pool

def place_dates(pool, dates, strength, rng, b2b_max=15, tries=60, fixed=()):
    """Greedy day-by-day placement honoring: one game per team per day, no 3-in-3, a cap on back-to-backs, road-trip/homestand lengths and a shared arena."""
    one = datetime.timedelta(days=1)
    days = [d for d in (dates.start + datetime.timedelta(days=i) for i in range((dates.reg_end - dates.start).days + 1)) if d not in dates.reserved()]
    wk = {0: 0.85, 1: 1.0, 2: 1.0, 3: 1.0, 4: 1.1, 5: 1.25, 6: 0.9}
    for attempt in range(tries):
        rem = list(pool); left = collections.Counter(); cmax = b2b_max + attempt // 4
        for h, a in rem: left[h] += 1; left[a] += 1
        top = sorted(strength, key=lambda t: -strength[t])[:14]; xmas = []; used_x = set()
        for g in sorted(rem, key=lambda g: -(strength[g[0]] + strength[g[1]])):
            if g[0] in top and g[1] in top and g[0] not in used_x and g[1] not in used_x and len(xmas) < 5: xmas.append(g); used_x |= {g[0], g[1]}
        for g in xmas: rem.remove(g); left[g[0]] -= 1; left[g[1]] -= 1
        play = collections.defaultdict(set); b2b = collections.Counter(); away = collections.Counter(); home = collections.Counter(); sched = []
        for g in fixed: play[g['home']].add(g['date']); play[g['away']].add(g['date'])
        for t in strength:                                              # Cup quarterfinal night and semifinal night: nearly every team plays (bridge games), so keep neighbors clean
            play[t].add(dates.qf[0]); play[t].add(dates.sf)
        for g in xmas: sched.append(dict(date=dates.christmas, home=g[0], away=g[1], kind='reg', note='Christmas Day')); play[g[0]].add(dates.christmas); play[g[1]].add(dates.christmas)
        wleft = sum(wk[d.weekday()] for d in days)
        for di, day in enumerate(days):
            if not rem: break
            dl = len(days) - di; w = wk[day.weekday()]; target = max(1, round(1.06 * len(rem) * w / wleft)); wleft -= w
            cand = sorted(rem, key=lambda g: -(left[g[0]] + left[g[1]]) / dl + rng.random() * 0.45 - 0.08 * (away[g[1]] + home[g[0]]))
            used = set(); picked = []; arenas = 0
            for h, a in cand:
                if h in used or a in used or (h in SHARED_ARENA and arenas): continue
                bad = False
                for t in (h, a):
                    p1, p2, n1 = (day - one) in play[t], (day - 2 * one) in play[t], (day + one) in play[t]
                    if (p1 and (p2 or n1)) or (n1 and (day + 2 * one) in play[t]): bad = True       # no 3 games in 3 days
                    elif (p1 or n1) and b2b[t] >= cmax: bad = True
                if bad or away[a] >= 7 + attempt // 8 or home[h] >= 9 + attempt // 8: continue
                picked.append((h, a)); used |= {h, a}; arenas += h in SHARED_ARENA
                if len(picked) >= target: break
            for h, a in picked:
                for t in (h, a):
                    if (day - one) in play[t] or (day + one) in play[t]: b2b[t] += 1
                    play[t].add(day)
                away[a] += 1; away[h] = 0; home[h] += 1; home[a] = 0
                rem.remove((h, a)); left[h] -= 1; left[a] -= 1; sched.append(dict(date=day, home=h, away=a, kind='reg', note='rivalry' if is_rivalry(h, a) else ''))
        if rem and len(rem) <= 140: _fill(rem, sched + list(fixed), days, dates, rng, cmax + 2, sched, slack=attempt // 3)
        if not rem: return sched
    raise RuntimeError('schedule placement failed')

def _fill(rem, sched, days, dates, rng, cmax, out, slack=0):
    """Second pass: slot leftover games into any day where both teams are idle without creating 3-in-3 or too many back-to-backs."""
    play = collections.defaultdict(set); arena = collections.Counter(); seq = collections.defaultdict(list)
    for g in sched:
        play[g['home']].add(g['date']); play[g['away']].add(g['date']); seq[g['home']].append((g['date'], 'H')); seq[g['away']].append((g['date'], 'A'))
        if g['home'] in SHARED_ARENA: arena[g['date']] += 1
    for t in list(play): play[t] |= {dates.qf[0], dates.sf}
    one = datetime.timedelta(days=1)
    def b2bs(t): return sum(1 for d in play[t] if d - one in play[t])
    def runs_ok(t, day, kind):
        lst = sorted(seq[t] + [(day, kind)]); rh = ra = mh = ma = 0
        for _, k in lst: rh = rh + 1 if k == 'H' else 0; ra = ra + 1 if k == 'A' else 0; mh, ma = max(mh, rh), max(ma, ra)
        return mh <= 9 + slack and ma <= 7 + slack
    for g in list(rem):
        h, a = g; order = days[:]; rng.shuffle(order)
        for day in order:
            if day in play[h] or day in play[a] or (h in SHARED_ARENA and arena[day]): continue
            bad = False
            for t in (h, a):
                prev, nxt = (day - one) in play[t], (day + one) in play[t]
                if (prev and nxt) or ((day - 2 * one) in play[t] and prev) or ((day + 2 * one) in play[t] and nxt): bad = True
                if (prev or nxt) and b2bs(t) >= cmax: bad = True
            if bad or not runs_ok(h, day, 'H') or not runs_ok(a, day, 'A'): continue
            seq[h].append((day, 'H')); seq[a].append((day, 'A'))
            out.append(dict(date=day, home=h, away=a, kind='reg', note='rivalry' if is_rivalry(h, a) else '')); play[h].add(day); play[a].add(day); arena[day] += h in SHARED_ARENA; rem.remove(g); break

def build(teams_conf, prev_w, strength, seed, year):
    rng = random.Random(seed); dates = Dates(year)
    for _ in range(20):
        try:
            pool = matchups(teams_conf, rng); groups = cup_groups(teams_conf, prev_w, rng); cup, pool = designate_cup(groups, pool, rng, dates)
            pool = reserve_bridge(pool, sorted(teams_conf), rng); reg = place_dates(pool, dates, strength, rng, fixed=cup)
            per = collections.Counter((g['date'], g['home']) for g in cup + reg if g['home'] in SHARED_ARENA)
            if per and max(per.values()) > 1 or any(sum(1 for g in cup + reg if g['date'] == d and g['home'] in SHARED_ARENA) > 1 for d in dates.cup_nights): continue
            return dict(games=sorted(cup + reg, key=lambda g: (g['date'], g['home'])), groups=groups, dates=dates)
        except RuntimeError: continue
    raise RuntimeError('schedule build failed')
