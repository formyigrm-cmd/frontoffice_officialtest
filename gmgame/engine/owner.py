"""Team finances and owner mood. Revenue = national media (equal) + local market x performance + playoff gates + star power + tax-pool share; profit = revenue - payroll - tax - operations."""
import collections, json
from . import finance as F
MARKET = {'big': ['NYK', 'LAL', 'GSW', 'BOS', 'CHI', 'LAC', 'PHI', 'MIA', 'BKN', 'DAL', 'HOU', 'TOR'], 'mid': ['ATL', 'PHX', 'CLE', 'DEN', 'MIN', 'WAS', 'SAC', 'POR', 'IND', 'MIL', 'ORL', 'CHA', 'DET'], 'small': ['MEM', 'NOP', 'OKC', 'SAS', 'UTA']}
TIER = {t: k for k, v in MARKET.items() for t in v}
LOCAL = {'big': 330e6, 'mid': 232e6, 'small': 160e6}
SCHEMA = "CREATE TABLE IF NOT EXISTS owner(abbr TEXT PRIMARY KEY, mood REAL, patience REAL, profit_target INTEGER, strikes INTEGER DEFAULT 0, status TEXT DEFAULT 'secure');"

def season_finances(pub, label, year, ttot, po_wins_home, growth=F.CAP_GROWTH):
    """ttot: {team: Counter(w, g, ...)}; po_wins_home: {team: number of home playoff games}. Writes team_finance and returns it."""
    cap = F.Cap(year, growth); scale = cap.cap / F.Cap(2027, growth).cap; pub.executescript(F.CON_SCHEMA)
    pay = {a: F.payroll(pub, a, year) + (pub.execute('select coalesce(sum(amount),0) from dead_money where abbr=? and year=?', (a, year)).fetchone()[0] if pub.execute("select 1 from sqlite_master where name='dead_money'").fetchone() else 0) for a in ttot}
    hist = collections.defaultdict(list)
    for a, s, t in pub.execute('select abbr, season, taxpayer from team_finance order by season'): hist[a].append(t)
    bills = {a: F.luxury_tax(p, cap.tax, repeater=sum(hist[a][-4:]) >= 3) if p > cap.tax else 0 for a, p in pay.items()}; share = F.tax_distribution(bills, list(ttot))
    star = {a: 0 for a in ttot}
    for tm, pts in pub.execute("select p.team, max(s.pts) from players p join season_stats s on s.player_id=p.id where s.season=? group by p.team", (label,)): star[tm] = 12e6 if (pts or 0) >= 27 else 5e6 if (pts or 0) >= 23 else 0
    out = {}
    for a, t in ttot.items():
        wp = t['w'] / max(1, t['g']); local = LOCAL[TIER.get(a, 'mid')] * scale * (0.86 + 0.40 * wp)
        rev = int(185e6 * scale + local + po_wins_home.get(a, 0) * 3.6e6 * scale + star[a] * scale + share[a]); floor_top_up = max(0, cap.floor - pay[a]); exp = int(pay[a] + floor_top_up + bills[a] + 246e6 * scale)
        out[a] = dict(payroll=pay[a], tax=bills[a], share=share[a], revenue=rev, expenses=exp, profit=rev - exp, taxpayer=int(bills[a] > 0))
        pub.execute('INSERT OR REPLACE INTO team_finance VALUES(?,?,?,?,?,?,?,?,?)', (a, label, pay[a], bills[a], share[a], rev, exp, rev - exp, int(bills[a] > 0)))
    pub.commit(); return out

def update_owner(pub, label, team, wins, playoff_round, profit, expected_wins):
    """Owner mood for the user's franchise. playoff_round: 0 missed, 1..4 = eliminated in that round (4 = lost Finals), 5 = champion."""
    pub.executescript(SCHEMA); row = pub.execute('select mood, patience, profit_target, strikes from owner where abbr=?', (team,)).fetchone()
    mood, patience, target, strikes = row if row else (60.0, 55.0, 25_000_000, 0)
    delta = 0.9 * (wins - expected_wins) + {0: -6, 1: 0, 2: 4, 3: 8, 4: 13, 5: 22}[playoff_round] + (profit - target) / 12e6
    mood = max(0.0, min(100.0, mood + delta * (1.0 - 0.004 * patience))); strikes = strikes + 1 if mood < 22 else 0
    status = 'fired' if strikes >= 2 else 'hot seat' if mood < 35 else 'secure' if mood >= 55 else 'uneasy'
    pub.execute('INSERT OR REPLACE INTO owner VALUES(?,?,?,?,?,?)', (team, mood, patience, target, strikes, status)); pub.commit(); return mood, status
