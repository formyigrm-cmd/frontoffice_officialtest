"""Possession-level game simulator (hidden-ratings layer). Pure Python, seeded RNG, no web imports.
Layers: player tendencies, matchup (lineup defense), fatigue, coach rotation, home court, per-night form (variance)."""
import math, random
from .attrs import GUARD, BIG

C = dict(KS=3.3, KB=1.1, KD=1.0, DK=0.012, HOME=0.013, NSF=0.115, TRIP=0.72, AND1=0.045, PA2=0.50, PA3=0.84, AST_REF=0.30, FORM_SD=0.028, NIGHT_SD=0.010, PACE_SD=0.02,
         FAT_P=0.035, T_SD=3.5, PUTBACK=2.4, T_MULT=1.0, STAB_UP=0.045, STAB_DN=0.03, REG=0.010, TECH=0.0007)
STATS = ('sec', 'pts', 'fgm', 'fga', 'tpm', 'tpa', 'ftm', 'fta', 'orb', 'drb', 'ast', 'stl', 'blk', 'tov', 'pf', 'pm')

class P:
    __slots__ = ('a', 'pid', 'pos', 'target', 'u', 'tov_r', 'fgf', 'p3s', 'p2', 'p3', 'ftp', 'orb', 'drb', 'ast_w', 'stl', 'blk', 'pfw', 'dq', 'stam', 'adj',
                 'sec', 'pts', 'fgm', 'fga', 'tpm', 'tpa', 'ftm', 'fta', 'orb_n', 'drb_n', 'ast', 'stl_n', 'blk_n', 'tov', 'pf', 'pm', 'fat', 'form', 'on', 'out', 'guard', 'big', 'techs', 't0')
    def __init__(self, a, adj):
        self.a = a; self.pid = a['pid']; self.pos = a['pos']; self.target = a['target_min'] * adj.get('tm', 1.0); self.t0 = self.target; self.adj = adj
        self.u = a['u'] * adj.get('u', 1.0); self.tov_r = a['tov_r'] * adj.get('tov', 1.0); self.fgf = a['p_fga'] / (a['p_fga'] + a['p_trip'])
        self.p3s = a['p3_share']; self.p2 = a['p2']; self.p3 = a['p3']; self.ftp = a['ftp']
        self.orb = a['orb_w'] * adj.get('orb', 1.0); self.drb = a['drb_w'] * adj.get('drb', 1.0); self.ast_w = a['ast_w'] * adj.get('ast', 1.0)
        self.stl = a['stl_w'] * adj.get('stl', 1.0); self.blk = a['blk_w'] * adj.get('blk', 1.0); self.pfw = a['pf_w']; self.dq = a['def_imp']; self.stam = a['stamina']
        self.guard = a['pos'] in GUARD; self.big = a['pos'] in BIG
        self.out = False

class T:
    def __init__(self, abbr, players, pace=100.0, off_adj=0.0, def_adj=0.0):
        self.abbr = abbr; self.players = players; self.pace = pace; self.off_adj = off_adj; self.def_adj = def_adj; self.on = []

def _cum(vals):
    out = []; s = 0.0
    for v in vals: s += v; out.append(s)
    return out
def _pick(cum, r):
    x = r * cum[-1]
    for i, c in enumerate(cum):
        if x < c: return i
    return len(cum) - 1

def _cache(t):
    on = t.on
    t.cu = _cum([p.u for p in on]); t.corb = _cum([p.orb + 1e-6 for p in on]); t.cdrb = _cum([p.drb + 1e-6 for p in on]); t.cstl = _cum([p.stl + 1e-6 for p in on])
    t.cblk = _cum([p.blk + 1e-6 for p in on]); t.cpf = _cum([p.pfw + 1e-6 for p in on])
    t.s_orb, t.s_drb, t.s_stl, t.s_blk = t.corb[-1], t.cdrb[-1], t.cstl[-1], t.cblk[-1]
    t.s_ast = sum(p.ast_w for p in on); t.dq = sum(p.dq for p in on) / 5.0

def _set_lineup(t, five):
    for p in t.on: p.on = False
    t.on = five
    for p in five: p.on = True
    _cache(t)

def _score(p, el_frac, q, left, margin, fouls_limit=6):
    d = (p.target * 60.0 * el_frac - p.sec) / 60.0
    s = d - 5.0 * max(0.0, p.fat - 0.55) + (0.9 if p.on else 0.0)
    if p.target <= 0: s -= 9.0
    if p.pf >= 3 and q <= 1: s -= 3.0
    elif p.pf >= 4 and q == 2: s -= 2.5
    elif p.pf >= 5: s -= 6.0
    if q >= 3 and left < 360 and abs(margin) <= 9: s += 3.0 * (p.target / 36.0) + (1.5 if p.on else 0)
    if q == 3 and left < 420 and abs(margin) >= 22: s = -0.5 * p.target + 0.2 * d - p.fat + (0.9 if p.on else 0.0) + (3 if p.target <= 0 else 0)
    return s

def _choose(t, el_frac, q, left, margin):
    cand = [p for p in t.players if not p.out and p.pf < 6]
    if len(cand) < 5: cand = [p for p in t.players if not p.out]
    sc = {id(p): _score(p, el_frac, q, left, margin) for p in cand}
    cand.sort(key=lambda p: -sc[id(p)]); five = cand[:5]; rest = cand[5:]
    if not any(p.guard for p in five):                     # keep at least one ball-handler and one big on the floor
        g = next((p for p in rest if p.guard), None)
        idx = [i for i in range(5) if not (five[i].big and sum(1 for x in five if x.big) == 1)]
        if g and idx: five[min(idx, key=lambda i: sc[id(five[i])])] = g
    if not any(p.big for p in five):
        b = next((p for p in rest if p.big), None)
        idx = [i for i in range(5) if not (five[i].guard and sum(1 for x in five if x.guard) == 1)]
        if b and idx: five[min(idx, key=lambda i: sc[id(five[i])])] = b
    return five

def _shot_dist(rng, is3, made):
    if is3:
        d = 23.75 + rng.expovariate(1 / 1.9)
        if d > 30 and rng.random() > 0.03: d = 23.75 + rng.random() * 5
        return round(d, 1)
    r = rng.random()
    return round(rng.uniform(0, 4) if r < 0.50 else rng.uniform(4, 10) if r < 0.68 else rng.uniform(10, 23), 1)

MODES = {'playoffs': dict(T_MULT=1.03, NSF=1.10, TECH=1.4, HOME=1.25), 'rivalry': dict(T_MULT=1.012, NSF=1.12, TECH=2.2, HOME=1.2)}

def simulate(H, A, rng, ev=None, c=C, start_fat=None, neutral=False, mode=None):
    """Simulate one game. H/A are T objects. Returns box dict. ev: optional list collecting structured events."""
    rnd = rng.random; gauss = rng.gauss
    if neutral or mode:
        c = dict(c)
        if mode in MODES:
            for k, m in MODES[mode].items(): c[k] = c.get(k, 0.0) * m if k != 'T_MULT' else c.get(k, 1.0) * m
        if neutral: c['HOME'] = 0.0
    teams = (A, H)
    for t in teams:
        for p in t.players:
            p.sec = p.pts = p.fgm = p.fga = p.tpm = p.tpa = p.ftm = p.fta = p.orb_n = p.drb_n = p.ast = p.stl_n = p.blk_n = p.tov = p.pf = p.pm = p.techs = 0
            p.fat = (start_fat or {}).get(p.pid, 0.0); p.form = gauss(0, c['FORM_SD']); p.on = False; p.out = False
        t.night = gauss(0, c['NIGHT_SD']); t.tf = [0] * 12; t.on = []; t.exp = 0.0; t.got = 0; t.hack_ok = rnd() < c.get('HACK_P', 0.6)
        starters = sorted([p for p in t.players], key=lambda p: -p.target)[:5]
        if not any(p.guard for p in starters):
            g = next((p for p in t.players if p.guard), None)
            if g and g not in starters: starters[-1] = g
        if not any(p.big for p in starters):
            b = next((p for p in t.players if p.big), None)
            if b and b not in starters: starters[-2] = b
        _set_lineup(t, starters)
    score = [0, 0]; tposs = c.get('T_MULT', 1.0) * 1440.0 / (((H.pace + A.pace) / 2.0) * (1 + gauss(0, c['PACE_SD'])))
    el = 0.0; q = 0; first = 0 if rnd() < 0.5 else 1; poss_n = [0, 0]
    qorder = [first, 1 - first, 1 - first, first]
    while True:
        qlen = 720.0 if q < 4 else 300.0; left = qlen; off_i = qorder[q] if q < 4 else (0 if rnd() < 0.5 else 1)
        if ev is not None: ev.append((q, int(left), 'period', None, None, qlen))
        # quarter start: re-evaluate lineups
        for i, t in enumerate(teams):
            new = _choose(t, min(el, 2880.0) / 2880.0, q, left, (score[i] - score[1 - i]))
            _set_lineup(t, new)
            if ev is not None: ev.append((q, int(left), 'lineup', i, None, [p.pid for p in new]))
        k = 0
        while left > 0:
            d = min(left, max(5.0, min(24.0, gauss(tposs, c['T_SD'])))); off = teams[off_i]; dfn = teams[1 - off_i]
            home_off = (off_i == 1); qi = min(q, 11); lead = score[off_i] - score[1 - off_i]
            hack = c.get('ENDGAME', 1) and dfn.hack_ok and q >= 3 and 1 <= lead <= 9 and ((lead <= 3 and left <= 21) or (lead <= 6 and left <= 38))   # intentional fouling
            if q >= 3 and not hack:
                if lead > 0 and left <= 48: d = min(left, max(d, rng.uniform(15.0, 23.0)))        # leader bleeds the clock
                elif lead < 0 and left <= 26: d = min(left, rng.uniform(4.0, 9.0))                 # trailing team shoots quickly
            et = int(max(0, left - d * 0.85))
            # --- possession ---
            adj = off.off_adj + dfn.def_adj + (c['HOME'] if home_off else -c['HOME'] * 0.35) + off.night - dfn.night * 0.4 - c['DK'] * dfn.dq
            prog = 0.0 if q == 0 else 0.5 if q == 1 else 0.8 if q == 2 else 1.0
            if lead > 9: adj -= min(c['STAB_UP'], 0.0030 * (lead - 9)) * prog          # leaders protect the lead (slow down, safer shots)
            elif lead < -9: adj += min(c['STAB_DN'], 0.0018 * (-lead - 9)) * prog      # trailing teams play faster / take smarter shots
            fb = c['REG'] * (off.got - off.exp); fb = -0.06 if fb < -0.06 else 0.06 if fb > 0.06 else fb
            adj -= fb
            pts_made = 0; nsf = False
            if rnd() < c['TECH']:                                    # technical foul (more common in rivalry games and the playoffs)
                cul, vic = (off, dfn) if rnd() < 0.5 else (dfn, off); tp = cul.on[_pick(cul.cpf, rnd())]; tp.techs += 1
                if tp.techs >= 2: tp.out = True; tp.pf = max(tp.pf, 0)
                sh = max(vic.on, key=lambda x: x.ftp); sh.fta += 1; vic.exp += sh.ftp
                made_t = rnd() < sh.ftp; vi = 1 if vic is teams[1] else 0
                if ev is not None: ev.append((q, et, 'technical', 0 if cul is teams[0] else 1, tp.pid, 'ejected' if tp.techs >= 2 else '')); ev.append((q, et, 'ft', vi, sh.pid, (1, int(made_t), 'technical', tp.pid)))
                if made_t:
                    sh.ftm += 1; sh.pts += 1; score[vi] += 1; vic.got += 1
                    for p_ in vic.on: p_.pm += 1
                    for p_ in cul.on: p_.pm -= 1
                    if ev is not None: ev.append((q, et, 'score', vi, None, (score[0], score[1])))
            if rnd() < c['NSF']:                                   # non-shooting foul by defense
                f = dfn.on[_pick(dfn.cpf, rnd())]; f.pf = min(6, f.pf + 1); dfn.tf[qi] += 1
                if f.pf >= 6: f.out = True
                if ev is not None: ev.append((q, et, 'foul', 1 - off_i, f.pid, 'personal'))
                if dfn.tf[qi] >= 5:
                    sh = off.on[_pick(off.cu, rnd())]; mk = 0
                    for n in range(2):
                        sh.fta += 1; off.exp += sh.ftp
                        if rnd() < sh.ftp: sh.ftm += 1; sh.pts += 1; pts_made += 1; mk += 1
                    if ev is not None: ev.append((q, et, 'ft', off_i, sh.pid, (2, mk, 'bonus', f.pid)))
                    # missed last FT is rebounded like any miss; simplified: possession continues as dead-ball unless made
            swap = True
            if hack:                                               # trailing defense fouls the ball-handler on purpose
                cu_f = _cum([(1.15 - x.ftp) * (x.u + 8.0) + 1e-6 for x in off.on]); sh = off.on[_pick(cu_f, rnd())]
                f = dfn.on[_pick(dfn.cpf, rnd())]; f.pf = min(6, f.pf + 1); dfn.tf[qi] += 1
                if f.pf >= 6: f.out = True
                d = min(left, rng.uniform(3.0, 8.0)); last = False
                et = int(left); mk = 0
                if ev is not None: ev.append((q, et, 'foul', 1 - off_i, f.pid, 'intentional'))
                for _ in range(2):
                    sh.fta += 1; off.exp += sh.ftp; last = rnd() < sh.ftp
                    if last: sh.ftm += 1; sh.pts += 1; pts_made += 1; mk += 1
                if ev is not None: ev.append((q, et, 'ft', off_i, sh.pid, (2, mk, 'intentional', f.pid)))
                if not last and rnd() < 0.12: swap = False
            while not hack:                                        # plays within a possession (putbacks loop)
                s = off.on[_pick(off.cu, rnd())]
                if rnd() < s.tov_r:
                    s.tov += 1; st_pid = None
                    if rnd() < min(0.85, c['KS'] * dfn.s_stl):
                        st = dfn.on[_pick(dfn.cstl, rnd())]; st.stl_n += 1; st_pid = st.pid
                    if ev is not None: ev.append((q, et, 'tov', off_i, s.pid, st_pid))
                    break
                if rnd() < (1.0 - s.fgf) * c['TRIP']:             # shooting-foul trip to the line
                    f = dfn.on[_pick(dfn.cpf, rnd())]; f.pf = min(6, f.pf + 1); dfn.tf[qi] += 1
                    if f.pf >= 6: f.out = True
                    n = 3 if rnd() < 0.10 else 2; last = False; mk = 0
                    for j in range(n):
                        s.fta += 1; off.exp += s.ftp; last = rnd() < s.ftp + s.form * 0.5
                        if last: s.ftm += 1; s.pts += 1; pts_made += 1; mk += 1
                    if ev is not None: ev.append((q, et, 'foul', 1 - off_i, f.pid, 'shooting')); ev.append((q, et, 'ft', off_i, s.pid, (n, mk, 'shooting', f.pid)))
                    if last: break
                    po = off.s_orb / (off.s_orb + 2.6 * c['KD'] * dfn.s_drb)
                    if rnd() < po * 0.6:
                        r = off.on[_pick(off.corb, rnd())]; r.orb_n += 1
                        if ev is not None: ev.append((q, et, 'reb', off_i, r.pid, True))
                        continue
                    r = dfn.on[_pick(dfn.cdrb, rnd())]; r.drb_n += 1
                    if ev is not None: ev.append((q, et, 'reb', 1 - off_i, r.pid, False))
                    break
                is3 = rnd() < s.p3s
                if q >= 3 and left <= 26 and lead == -3: is3 = True                  # down three: go for the tie
                elif q >= 3 and left <= 26 and lead == -2 and rnd() < 0.35: is3 = True
                p = (s.p3 if is3 else s.p2) + adj + s.form - c['FAT_P'] * s.fat
                p = 0.05 if p < 0.05 else 0.85 if p > 0.85 else p
                s.fga += 1; off.exp += p * (3 if is3 else 2)
                if is3: s.tpa += 1
                dist = _shot_dist(rng, is3, False)
                if rnd() < p:
                    s.fgm += 1; v = 3 if is3 else 2; s.pts += v; pts_made += v
                    if is3: s.tpm += 1
                    pa = (c['PA3'] if is3 else c['PA2']) * min(1.6, (off.s_ast - s.ast_w) / (c['AST_REF'] * 0.8))
                    ap = None
                    if rnd() < pa:
                        w = _cum([x.ast_w + 1e-6 if x is not s else 0.0 for x in off.on])
                        if w[-1] > 0: a_p = off.on[_pick(w, rnd())]; a_p.ast += 1; ap = a_p.pid
                    if ev is not None: ev.append((q, et, 'fg', off_i, s.pid, (v, True, dist, ap, None, None, False)))
                    if rnd() < c['AND1']:
                        s.fta += 1; off.exp += s.ftp; mk = 0
                        if rnd() < s.ftp: s.ftm += 1; s.pts += 1; pts_made += 1; mk = 1
                        if ev is not None: ev.append((q, et, 'ft', off_i, s.pid, (1, mk, 'and1', None)))
                    break
                bp = None
                if not is3 and rnd() < min(0.4, c['KB'] * dfn.s_blk):
                    b_p = dfn.on[_pick(dfn.cblk, rnd())]; b_p.blk_n += 1; bp = b_p.pid
                po = off.s_orb / (off.s_orb + 2.6 * c['KD'] * dfn.s_drb)
                if rnd() < po:
                    r = off.on[_pick(off.corb, rnd())]; r.orb_n += 1
                    if ev is not None: ev.append((q, et, 'fg', off_i, s.pid, (3 if is3 else 2, False, dist, None, bp, r.pid, True)))
                    continue
                r = dfn.on[_pick(dfn.cdrb, rnd())]; r.drb_n += 1
                if ev is not None: ev.append((q, et, 'fg', off_i, s.pid, (3 if is3 else 2, False, dist, None, bp, r.pid, False)))
                break
            if pts_made:
                score[off_i] += pts_made; off.got += pts_made
                for p_ in off.on: p_.pm += pts_made
                for p_ in dfn.on: p_.pm -= pts_made
                if ev is not None: ev.append((q, et, 'score', off_i, None, (score[0], score[1])))
            poss_n[off_i] += 1
            # --- clock, fatigue, minutes ---
            left -= d; el += d
            for t in teams:
                for p_ in t.players:
                    if p_.on: p_.sec += d; p_.fat += d / (1500.0 * p_.stam)
                    elif p_.fat > 0: p_.fat = max(0.0, p_.fat - d / 900.0)
            k += 1
            if k % 3 == 0 or any(p_.out for p_ in teams[0].on + teams[1].on):
                for i, t in enumerate(teams):
                    new = _choose(t, min(el, 2880.0) / 2880.0, q, left, score[i] - score[1 - i])
                    if set(map(id, new)) != set(map(id, t.on)):
                        if ev is not None: ev.append((q, int(left), 'sub', i, None, ([p.pid for p in new if p not in t.on], [p.pid for p in t.on if p not in new])))
                        _set_lineup(t, new)
            if swap: off_i = 1 - off_i
        q += 1
        if q >= 4 and score[0] != score[1]: break
        if q > 9: break                                              # safety
    if ev is not None: ev.append((q - 1, 0, 'final', None, None, (score[0], score[1])))
    box = dict(score=score, ot=max(0, q - 4), poss=poss_n, teams=[])
    for t in teams:
        box['teams'].append([dict(pid=p.pid, min=round(p.sec / 60.0, 1), pts=p.pts, fgm=p.fgm, fga=p.fga, tpm=p.tpm, tpa=p.tpa, ftm=p.ftm, fta=p.fta, reb=p.orb_n + p.drb_n, orb=p.orb_n,
                                  ast=p.ast, stl=p.stl_n, blk=p.blk_n, tov=p.tov, pf=p.pf, pm=p.pm, tf=p.techs) for p in t.players if p.sec > 0])
    return box
