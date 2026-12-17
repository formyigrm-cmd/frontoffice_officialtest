"""Offseason contract market: waive retired deals, rookie contracts, option decisions, AI re-signings, free agency under cap/exception rules, roster legality.
Called from offseason.roll(market=...) after players have aged, retired and been drafted."""
import collections, json
from . import finance as F

def _value(a): return a['ovr'] + (0.35 * max(0, a['pot'] - a['ovr']) if a['age'] <= 24 else 0) - 0.5 * max(0, a['age'] - 33)

class Ledger:
    """In-memory view of contracts for one offseason; flushed to the DB at the end."""
    def __init__(self, pub, year):
        self.pub, self.year = pub, year; self.c = {}; self.dead = collections.defaultdict(int)
        for pid, team, kind, sy, bird, nt, kick, note in pub.execute('select player_id,team,kind,signed_year,bird,no_trade,kicker,note from contracts'): self.c[pid] = dict(team=team, kind=kind, signed=sy, bird=bird, nt=nt, kick=kick, note=note or '', years={})
        for pid, y, s, st in pub.execute('select player_id,year,salary,status from contract_years'):
            if pid in self.c: self.c[pid]['years'][y] = (s, st)
    def salary(self, pid, year=None): c = self.c.get(pid); return c['years'].get(year or self.year, (0, ''))[0] if c else 0
    def payroll(self, team, players):
        return sum(self.salary(p['pid']) for p in players if p['team'] == team and self.c.get(p['pid'], {}).get('kind') != 'two_way') + self.dead.get(team, 0)
    def set(self, pid, team, kind, years, status=None, note='', bird='full'):
        self.c[pid] = dict(team=team, kind=kind, signed=self.year, bird=bird, nt=0, kick=0.0, note=note, years={self.year + k: (s, (status[k] if status else 'guaranteed')) for k, s in enumerate(years)})
    def drop(self, pid): self.c.pop(pid, None)
    def flush(self):
        self.pub.execute('DELETE FROM contracts'); self.pub.execute('DELETE FROM contract_years')
        self.pub.executemany('INSERT INTO contracts VALUES(?,?,?,?,?,?,?,?)', [(pid, c['team'], c['kind'], c['signed'], c['bird'], c['nt'], c['kick'], c['note']) for pid, c in self.c.items()])
        self.pub.executemany('INSERT INTO contract_years VALUES(?,?,?,?)', [(pid, y, s, st) for pid, c in self.c.items() for y, (s, st) in c['years'].items()])
        self.pub.execute('CREATE TABLE IF NOT EXISTS dead_money(abbr TEXT, year INTEGER, amount INTEGER, PRIMARY KEY(abbr, year))'); self.pub.execute('DELETE FROM dead_money WHERE year>=?', (self.year,))
        self.pub.executemany('INSERT INTO dead_money VALUES(?,?,?)', [(t, self.year, a) for t, a in self.dead.items() if a])

def _years_for(age, share, rng): return 1 if age >= 35 else rng.randint(1, 2) if age >= 33 else rng.randint(1, 3) if share < 0.05 else rng.randint(2, 4) if age < 31 else rng.randint(2, 3)
def _schedule(first, years, rng, cap_max): r = rng.uniform(0.0, 0.07); return [min(cap_max, int(first * (1 + r) ** k)) for k in range(years)]

def offseason_moves(pub, pri, active, byteam, pool, summary, rng, year, growth=F.CAP_GROWTH):
    cap = F.Cap(year, growth); L = Ledger(pub, year); pers = collections.defaultdict(dict)
    for pid, k, v in pri.execute('select player_id,k,v from personality'): pers[pid][k] = v
    ex = collections.defaultdict(lambda: dict(mle=1, bae=1))                                     # per-team exception availability this summer
    # 0) retired / left players: obligations end
    gone = [r[0] for r in pub.execute("select id from players where team='RET'")]
    for pid in gone: L.drop(pid)
    # 1) rookie contracts from the draft
    idx = {(a['team'], a['name']): pid for pid, a in active.items()}
    for pick, team, name, pos, age, ovr, pot, hype, gen in summary.get('draft', []):
        pid = idx.get((team, name))
        if pid is None: continue
        if pick <= 30: base = cap.rookie_scale(pick); L.set(pid, team, 'rookie', [int(base * 1.05 ** k) for k in range(4)], ['guaranteed', 'guaranteed', 'team_option', 'team_option'], note=f'#{pick} pick rookie scale', bird='non')
        else: L.set(pid, team, 'min', [cap.min_salary(0), cap.min_salary(1)], ['guaranteed', 'non_guaranteed'], note=f'#{pick} pick', bird='non')
    # 2) expirations and options
    summary['expired'] = []; summary['options'] = []
    for team, lst in list(byteam.items()):
        if team == 'FA': continue
        for a in list(lst):
            pid = a['pid']; c = L.c.get(pid)
            if c is None: continue                                                                 # (new undrafted signees get contracts in step 5)
            cur = c['years'].get(year)
            if cur is None:                                                                         # contract ran out: team decides on a re-sign
                rank = sorted([_value(x) for x in lst], reverse=True).index(_value(a)) + 1; pay = L.payroll(team, [x for x in active.values()]); ask = F.market_share(a['ovr'], a['age'], a['pot']) * cap.cap * rng.uniform(0.92, 1.12)
                loyal = pers[pid].get('loyal', 0.4); money = pers[pid].get('money', 0.4)
                p_stay = (0.97 if rank <= 3 else 0.80 if rank <= 7 else 0.50 if rank <= 10 else 0.25) + 0.15 * (loyal - 0.4) - 0.12 * (money - 0.4) - (0.0 if rank <= 3 else 0.30 if pay + ask > cap.apron2 else 0.10 if pay + ask > cap.apron1 else 0.0)
                if a['age'] >= 35: p_stay -= 0.3
                if rng.random() < p_stay:
                    yrs = _years_for(a['age'], ask / cap.cap, rng); disc = 0.95 if loyal > 0.6 else 1.0
                    L.set(pid, team, 'standard', _schedule(min(cap.max_salary(5), max(cap.min_salary(3), int(ask * disc))), yrs, rng, cap.max_salary(8)), note='re-signed'); summary['expired'].append((a['name'], team, 're-signed'))
                else:
                    L.drop(pid); a['team'] = 'FA'; lst.remove(a); pool.append(a); summary['expired'].append((a['name'], team, 'left in free agency'))
            else:
                sal, st = cur
                if st == 'player_option':                                                           # exercise it only if the open market pays less
                    mkt = F.market_share(a['ovr'], a['age'], a['pot']) * cap.cap
                    if mkt > sal * 1.12 and rng.random() < 0.8: L.drop(pid); a['team'] = 'FA'; lst.remove(a); pool.append(a); summary['options'].append((a['name'], team, 'declined player option'))
                    else: summary['options'].append((a['name'], team, 'exercised player option'))
                elif st == 'team_option':
                    rank = sorted([_value(x) for x in lst], reverse=True).index(_value(a)) + 1
                    if rank > 11 and a['ovr'] < 58 and rng.random() < 0.7: L.drop(pid); a['team'] = 'FA'; lst.remove(a); pool.append(a); summary['options'].append((a['name'], team, 'team option declined'))
    # 3) free agency: stars go to cap space, others to exceptions, the rest sign near the minimum
    def team_pay(t): return L.payroll(t, active.values())
    def roster(t): return byteam.get(t, [])
    def sign(a, t, salary, years, via):
        L.set(a['pid'], t, 'min' if salary <= cap.min_salary(2) * 1.1 else 'standard', _schedule(salary, years, rng, cap.max_salary(8)), note=f'signed via {via}', bird='non'); a['team'] = t; byteam.setdefault(t, []).append(a)
        if a in pool: pool.remove(a)
        summary.setdefault('signings', []).append((a['name'], t, salary, via))
    teams = [t for t in byteam if t != 'FA']
    for rnd in range(9):
        decay = 0.88 ** rnd                                                                          # unsigned free agents lower their price round by round
        for a in sorted(list(pool), key=lambda x: -_value(x)):
            if a['pid'] in L.c and L.c[a['pid']]['team'] != 'FA': continue
            share = F.market_share(a['ovr'], a['age'], a['pot']); ask = int(max(cap.min_salary(1), share * cap.cap * rng.uniform(0.95, 1.12) * decay))
            cands = []
            for t in teams:
                n = len(roster(t))
                if n >= 17: continue
                pay = team_pay(t); room = cap.cap - pay
                if room >= ask: cands.append((3 + rng.random() + 0.02 * (15 - n), t, ask, 'cap space'))
                elif ask <= cap.nt_mle and ex[t]['mle'] and pay + ask <= cap.apron1 and room < cap.min_salary(1): cands.append((2 + rng.random(), t, min(ask, cap.nt_mle), 'non-taxpayer MLE'))
                elif ask <= cap.tp_mle and ex[t]['mle'] and pay + ask <= cap.apron2 and pay >= cap.apron1 - 1: cands.append((1.6 + rng.random(), t, min(ask, cap.tp_mle), 'taxpayer MLE'))
                elif ask <= cap.bae and ex[t]['bae'] and pay + ask <= cap.apron1: cands.append((1.4 + rng.random(), t, min(ask, cap.bae), 'bi-annual exception'))
                elif n < 15 and ask <= cap.min_salary(3) * 1.25: cands.append((0.8 + rng.random() * 0.3, t, cap.min_salary(max(0, a['age'] - 21)), 'minimum contract'))
            if not cands: continue
            cands.sort(reverse=True); _, t, sal, via = cands[0]
            if via == 'non-taxpayer MLE' or via == 'taxpayer MLE': ex[t]['mle'] = 0
            if via == 'bi-annual exception': ex[t]['bae'] = 0
            sign(a, t, sal, _years_for(a['age'], share, rng), via)
    # 4) roster legality: cut down to 15 (guaranteed money becomes dead cap), fill to 14 at the minimum
    for t in teams:
        lst = roster(t)
        for a in lst:                                                                              # players who changed teams in the fill step keep a legal contract
            if a['pid'] not in L.c: L.set(a['pid'], t, 'min', [cap.min_salary(max(0, a['age'] - 21))], note='signed', bird='non')
            elif L.c[a['pid']]['team'] != t: L.c[a['pid']]['team'] = t
        while len(lst) > 15:
            cut = min(lst, key=lambda x: _value(x)); lst.remove(cut); cut['team'] = 'FA'; pool.append(cut); c = L.c.pop(cut['pid'], None)
            if c: L.dead[t] += sum(s for y, (s, st) in c['years'].items() if y == year and st != 'non_guaranteed')
        while len(lst) < 14 and pool:
            best = max(pool, key=_value); pool.remove(best); best['team'] = t; lst.append(best); L.set(best['pid'], t, 'min', [cap.min_salary(max(0, best['age'] - 21))], note='signed', bird='non')
    for t in teams:                                                                                # contract team column always mirrors the roster
        for a in roster(t):
            if a['pid'] in L.c: L.c[a['pid']]['team'] = t
    for pid, a in active.items():
        if a['team'] == 'FA' and pid in L.c: L.drop(pid)
    L.flush(); return L
