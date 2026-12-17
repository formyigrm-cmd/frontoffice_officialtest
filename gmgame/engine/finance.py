"""Salary cap, luxury tax, aprons, exceptions, trade salary-matching, rookie scale, contracts. Figures follow the 2026-27 league numbers (cap $164.961M) and grow 6.5%/year.
Sources for the rules: NBA/ESPN CBA explainers and Hoops Rumors summaries of the 2023 CBA (verified Dec 2026)."""
import math, random, json, sqlite3, os, collections
CAP_2026 = 164_961_000
CAP_GROWTH = 0.065                       # the CBA allows up to 10% a year; the game uses 6.5% unless a save overrides it
def cap_for(year, growth=CAP_GROWTH): return int(round(CAP_2026 * (1 + growth) ** (year - 2026), -3))

class Cap:
    """All league-wide dollar thresholds for one season (year = year the season starts)."""
    def __init__(self, year, growth=CAP_GROWTH):
        c = self.cap = cap_for(year, growth); self.year = year
        self.tax = int(c * 200_428_000 / 164_961_000); self.apron1 = int(c * 209_015_000 / 164_961_000); self.apron2 = int(c * 221_686_000 / 164_961_000)
        self.floor = int(0.90 * c)                                           # minimum team salary: 90% of the cap
        self.nt_mle = int(0.0912 * c); self.tp_mle = int(6_064_000 * c / 164_961_000); self.room = int(0.05678 * c); self.bae = int(0.0332 * c)
        self.t1 = int(0.055147 * c); self.t2 = int(0.21411 * c)              # salary-matching bands (7.5M / 29M in 2023 money)
        self.cash_limit = int(0.0435 * c); self.roster_min, self.roster_max, self.two_way_max = 14, 15, 3
    def max_salary(self, yos): return int(self.cap * (0.25 if yos <= 6 else 0.30 if yos <= 9 else 0.35))
    def min_salary(self, yos): return int(self.cap * (0.00821 + 0.00143 * min(max(yos, 0), 10)))
    def two_way(self): return int(0.0041 * self.cap)
    def rookie_scale(self, pick):
        """First-year salary of a first-round pick (1-30): about 9% of the cap at #1 down to about 2% at #30."""
        return int(self.cap * 0.0895 * (0.229 ** ((pick - 1) / 29.0)))
    def status(self, payroll):
        return 'under_cap' if payroll < self.cap else 'over_cap' if payroll < self.tax else 'taxpayer' if payroll < self.apron1 else 'first_apron' if payroll < self.apron2 else 'second_apron'

def luxury_tax(payroll, tax_line, repeater=False):
    """Tiered tax: $1.50 per $1 over for the first $5M, then 1.75, 2.50, 3.25, then +$0.50 per further $5M. Repeaters pay $1.00 more per bracket."""
    over = max(0, payroll - tax_line); rates = [1.50, 1.75, 2.50, 3.25]; tax = 0.0; i = 0
    while over > 0:
        rate = rates[i] if i < 4 else 3.25 + 0.5 * (i - 3); rate += 1.0 if repeater else 0.0
        chunk = min(over, 5_000_000); tax += chunk * rate; over -= chunk; i += 1
    return int(round(tax))

def tax_distribution(tax_bills, teams):
    """Half of all tax money is shared equally among the teams that did not pay tax (a simplification of the CBA's allocation)."""
    pool = sum(tax_bills.values()) * 0.5; payers = {t for t, b in tax_bills.items() if b > 0}; rec = [t for t in teams if t not in payers]
    return {t: (int(pool / len(rec)) if t in rec else 0) for t in teams}

# ---------------- trades ----------------
def max_incoming(cap, outgoing, post_payroll_if_matching):
    """Largest incoming salary allowed by matching for a team that is over the cap after the trade."""
    if post_payroll_if_matching > cap.apron1: return outgoing                                  # above the first apron: no more than you send out
    if outgoing <= cap.t1: return 2 * outgoing + 250_000
    if outgoing <= cap.t2: return outgoing + cap.t1
    return int(1.25 * outgoing + 250_000)

def trade_check(cap, payroll, out_players, in_players):
    """payroll: team payroll before the trade; out_players/in_players: lists of salaries. Returns (ok, reason, flags)."""
    out, inc = sum(out_players), sum(in_players); post = payroll - out + inc; flags = {}
    if inc <= out: return True, 'takes back no more salary than it sends out', flags
    if post <= cap.cap: return True, 'fits under the cap after the trade', flags
    if payroll < cap.cap and post <= cap.cap + 250_000: return True, 'absorbed into cap space', flags
    pre_status = cap.status(payroll)
    if pre_status == 'second_apron' or post > cap.apron2:
        if max(in_players, default=0) <= max(out_players, default=0) and inc <= out: return True, 'second-apron team matches one-for-one', flags
        return False, 'second-apron teams cannot take back more salary or aggregate salaries', flags
    allow = max_incoming(cap, out, post)
    if inc > allow: return False, f'incoming salary {inc:,} exceeds the matching limit {allow:,}', flags
    if post > cap.apron1: return False, 'trade would push the team above the first apron while taking back more salary than it sends', flags
    if inc > 1.10 * out + 100_000: flags['hard_cap'] = 'apron1'                                   # taking back >110% hard-caps the team at the first apron
    return True, 'salary matches', flags

def stepien_ok(first_round_owned_years, years):
    """No team may be left without a first-round pick in consecutive future drafts. first_round_owned_years: set of draft years owned (own or acquired)."""
    for y in years:
        if y not in first_round_owned_years and (y + 1) in years and (y + 1) not in first_round_owned_years: return False
    return True

# ---------------- contracts ----------------
ANCHORS = [(40, 0.0), (50, 0.011), (55, 0.018), (60, 0.03), (65, 0.05), (70, 0.085), (75, 0.13), (80, 0.19), (85, 0.25), (90, 0.30), (95, 0.35), (100, 0.36)]
def market_share(ovr, age=27, pot=None):
    """Fraction of the cap a player of this hidden overall commands on the open market (a hidden league-wide pay scale)."""
    o = ovr + (0.30 * max(0, (pot or ovr) - ovr) if age <= 25 else 0)
    for (a, x), (b, y) in zip(ANCHORS, ANCHORS[1:]):
        if o <= b: v = x + (y - x) * (o - a) / (b - a); break
    else: v = ANCHORS[-1][1]
    if age >= 32: v *= 0.96 ** (age - 31)
    return max(0.0, v)

CON_SCHEMA = """
CREATE TABLE IF NOT EXISTS contracts(player_id TEXT PRIMARY KEY, team TEXT, kind TEXT, signed_year INTEGER, bird TEXT, no_trade INTEGER DEFAULT 0, kicker REAL DEFAULT 0, note TEXT);
CREATE TABLE IF NOT EXISTS contract_years(player_id TEXT, year INTEGER, salary INTEGER, status TEXT, PRIMARY KEY(player_id, year));
CREATE TABLE IF NOT EXISTS team_finance(abbr TEXT, season TEXT, payroll INTEGER, tax INTEGER, tax_share INTEGER, revenue INTEGER, expenses INTEGER, profit INTEGER, taxpayer INTEGER, PRIMARY KEY(abbr, season));
"""
def payroll(pub, team, year):
    r = pub.execute("select coalesce(sum(cy.salary),0) from contracts c join contract_years cy on cy.player_id=c.player_id and cy.year=? join players p on p.id=c.player_id where p.team=? and c.kind in ('standard','rookie','min')", (year, team)).fetchone(); return int(r[0])
def two_way_count(pub, team): return pub.execute("select count(*) from contracts c join players p on p.id=c.player_id where p.team=? and c.kind='two_way'", (team,)).fetchone()[0]

def generate_contracts(save, year, rng, growth=CAP_GROWTH):
    """Create realistic contracts for every rostered player (run once on a fresh save)."""
    cap = Cap(year, growth); pub = sqlite3.connect(os.path.join(save, 'public.db')); pri = sqlite3.connect(os.path.join(save, 'private.db')); pub.executescript(CON_SCHEMA)
    ovr = dict(pri.execute('select player_id, ovr from ratings')); pot = dict(pri.execute('select player_id, pot from potential'))
    teams = {a: (w, l, mov) for a, w, l, mov in pub.execute('select abbr,w,l,mov from teams')}
    rows = pub.execute("select id,team,exp,born,pos from players where team not in ('RET','FA')").fetchall(); import datetime
    from .bios import age_at
    start = datetime.date(year, 10, 1); info = {r[0]: dict(team=r[1], exp=r[2] or 0, age=age_at(r[3], start), pos=r[4]) for r in rows}
    # draft classes by years of experience for rookie-scale assignment
    by_exp = collections.defaultdict(list)
    for pid, i in info.items():
        if i['exp'] <= 3 and i['age'] <= 24: by_exp[i['exp']].append(pid)
    rookie = {}
    for e, lst in by_exp.items():
        lst.sort(key=lambda p: -(pot[p] * 0.6 + ovr[p] * 0.4))
        for rank, pid in enumerate(lst, 1):
            if rank <= 30: rookie[pid] = (rank, e)
    ins_c, ins_y = [], []
    for pid, i in info.items():
        o, p, age, yos = ovr[pid], pot[pid], i['age'], i['exp']; kind = 'standard'; note = ''
        mn = cap.min_salary(yos); mx = cap.max_salary(yos)
        if pid in rookie:
            pick, e = rookie[pid]; base = cap.rookie_scale(pick); left = max(1, 4 - e); kind = 'rookie'; sal = [int(base * 1.05 ** (e + k)) for k in range(left)]
            st = ['guaranteed' if k < max(0, 2 - e) else 'team_option' for k in range(left)]; note = f'#{pick} pick rookie scale'
        else:
            mv = market_share(o, age, p) * cap.cap * rng.uniform(0.80, 1.20); cur = min(mx, max(mn, int(mv)))
            if o < 52 and age <= 24 and rng.random() < 0.5: kind = 'two_way'; cur = cap.two_way(); left = 1
            else:
                left = 1 if age >= 35 else rng.randint(1, 3) if age >= 32 else rng.randint(1, 4) if mv < 0.12 * cap.cap else rng.randint(2, 4)
                if cur <= cap.min_salary(yos) * 1.05: kind = 'min'
            r = rng.uniform(-0.04, 0.07); sal = [min(mx, int(cur * (1 + r) ** k)) for k in range(left)]; st = ['guaranteed'] * left
            if left >= 3 and rng.random() < 0.12: st[-1] = 'player_option'
        nt = 1 if (o >= 88 and yos >= 8 and rng.random() < 0.30) else 0; kick = 0.15 if (o >= 85 and kind == 'standard' and rng.random() < 0.25) else 0.0
        ins_c.append((pid, i['team'], kind, year - (1 if kind != 'rookie' else yos), 'full' if yos >= 3 else 'early' if yos >= 2 else 'non', nt, kick, note))
        for k, s in enumerate(sal): ins_y.append((pid, year + k, s, st[k]))
    pub.execute('DELETE FROM contracts'); pub.execute('DELETE FROM contract_years'); pub.executemany('INSERT INTO contracts VALUES(?,?,?,?,?,?,?,?)', ins_c); pub.executemany('INSERT INTO contract_years VALUES(?,?,?,?)', ins_y)
    # scale veteran salaries so payrolls look like a real league (contenders spend more); roster slots may not exceed the max salary
    for a, (w, l, mov) in teams.items():
        target = cap.cap * max(0.93, min(1.50, 1.12 + 0.60 * (w / (w + l) - 0.5) + rng.gauss(0, 0.07)))
        vets = [r[0] for r in pub.execute("select c.player_id from contracts c join players p on p.id=c.player_id where p.team=? and c.kind='standard'", (a,))]
        for _ in range(4):                                                  # a few passes so max/min salary clamps still land near the target (and above the 90% floor)
            cur = payroll(pub, a, year); vsum = sum(pub.execute('select salary from contract_years where player_id=? and year=?', (pid, year)).fetchone()[0] for pid in vets); fixed = cur - vsum
            if not vsum: break
            f = max(0.6, min(1.8, (max(target, cap.floor * 1.01) - fixed) / vsum))
            if abs(f - 1) < 0.01: break
            for pid in vets:
                yos = next(i['exp'] for p_, i in info.items() if p_ == pid); mx = cap.max_salary(yos); mn = cap.min_salary(yos)
                for y, sal in pub.execute('select year, salary from contract_years where player_id=?', (pid,)).fetchall(): pub.execute('UPDATE contract_years SET salary=? WHERE player_id=? AND year=?', (max(mn, min(mx, int(sal * f))), pid, y))
    pub.commit(); return cap
