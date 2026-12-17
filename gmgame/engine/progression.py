"""Yearly progression, regression, retirement. Operates on the derived simulation attributes (hidden) and the hidden overall."""
import math
from .attrs import GUARD, clip

BASE = {19: 4.6, 20: 4.0, 21: 3.2, 22: 2.4, 23: 1.7, 24: 1.0, 25: 0.5, 26: 0.2, 27: 0.0, 28: -0.2, 29: -0.55, 30: -0.95, 31: -1.35, 32: -1.8, 33: -2.4, 34: -3.0, 35: -3.6, 36: -4.1}
def base_delta(age): return BASE.get(age, BASE[19] if age < 19 else BASE[36] - 0.4 * (age - 36))

def yearly_delta(age, ovr, pot, rng):
    """Change in hidden overall from `age` to age+1."""
    m = base_delta(age)
    if age <= 25: m *= 0.55 + 0.045 * max(0, pot - ovr) * 1.0 if pot > ovr else 0.35       # potential gap drives growth
    sd = 2.6 if age <= 22 else 2.0 if age <= 26 else 1.7
    d = rng.gauss(m, sd)
    if ovr >= 85 and d > 0: d *= 0.55                     # stars have little room above them
    if ovr >= 92 and d > 0: d *= 0.5
    return clip(d, -9.0, 11.0)

def conv(age): return 1.0 / (1.0 + math.exp(-(age - 33.0) / 1.6))

def apply(a, d_ovr, age_old, rng):
    """Mutate derived-attribute dict `a` for one year of change. d_ovr: overall change. Athleticism fades, IQ keeps rising, scoring guards convert to playmakers."""
    k = d_ovr
    a['p2'] = clip(a['p2'] + 0.0028 * k, 0.34, 0.76); a['p3'] = clip(a['p3'] + 0.0022 * k, 0.20, 0.48); a['ftp'] = clip(a['ftp'] + 0.002 * k, 0.4, 0.96)
    a['tov_r'] = clip(a['tov_r'] * (1 - 0.008 * k), 0.04, 0.30); a['def_imp'] = clip(a['def_imp'] + 0.045 * k, -2.6, 2.6)
    for key in ('ast_w', 'orb_w', 'drb_w', 'stl_w', 'blk_w'): a[key] *= max(0.6, 1 + 0.007 * k)
    a['u'] = clip(a['u'] * (1 + 0.004 * k), 8, 40)
    age_new = age_old + 1
    if age_new >= 29:                                     # athletic decline: steals, blocks, rebounding, stamina
        f = 0.985 ** (age_new - 28)
        for key in ('stl_w', 'blk_w', 'orb_w'): a[key] *= f
        a['stamina'] = clip(a['stamina'] * 0.99, 0.6, 1.3)
    if age_new <= 33:                                     # experience: fewer turnovers, smarter team defense, better passing
        a['tov_r'] *= 0.992; a['def_imp'] = clip(a['def_imp'] + 0.02, -2.6, 2.6); a['ast_w'] *= 1.008
        a['iq'] = clip(a.get('iq', 0.4) + 0.025, 0, 1.2)
    if a.get('scoring_guard'):                            # scoring guards drift into playmakers, mostly from the early 30s into the mid-30s
        dc = conv(age_new) - conv(age_old)
        a['u'] *= 1 - 0.20 * dc; a['p3_share'] = clip(a['p3_share'] * (1 - 0.30 * dc), 0.05, 0.75); a['ast_w'] *= 1 + 1.0 * dc; a['tov_r'] *= 1 - 0.12 * dc
        a['p_fga'] = clip(a['p_fga'] * (1 - 0.05 * dc), 0.4, 0.95)
        if conv(age_new) > 0.55 and a['pos'] == 'SG': a['pos'] = 'PG'
    return a

RET_BASE = {32: 0.03, 33: 0.08, 34: 0.20, 35: 0.35, 36: 0.52, 37: 0.70, 38: 0.85}
def retire_prob(age, ovr):
    p = RET_BASE.get(age, 0.0 if age < 32 else 0.95)
    p *= 1.8 if ovr < 60 else 1.35 if ovr < 70 else 1.0 if ovr < 78 else 0.5 if ovr < 86 else 0.22
    if age >= 29 and ovr < 46: p = max(p, 0.4)
    return min(0.97, p)

def leaves_league_prob(age, ovr, on_roster_rank):
    """Low-end players who can't hold a roster spot drift out (overseas, G League career, left the game)."""
    base = 0.0
    if ovr < 50: base = 0.18 if age <= 24 else 0.40 if age <= 29 else 0.6
    elif age >= 30 and ovr < 58: base = 0.30
    elif age >= 28 and ovr < 54: base = 0.35
    return base * (1.0 if on_roster_rank > 12 else 0.5)
