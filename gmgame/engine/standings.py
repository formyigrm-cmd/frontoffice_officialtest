"""Standings with NBA-style tiebreakers (division winner, head-to-head, division/conference record, record vs playoff teams, point differential, then a stable coin flip)."""
import collections, hashlib
from .calendar import DIV_OF

def records(games, conf_of):
    """games: iterable of dict(home, away, hs, as_) that count toward standings."""
    r = {t: collections.Counter() for t in conf_of}; h2h = collections.Counter()
    for g in games:
        h, a, hs, as_ = g['home'], g['away'], g['hs'], g['as_']; w, l = (h, a) if hs > as_ else (a, h)
        r[w]['w'] += 1; r[l]['l'] += 1; h2h[(w, l)] += 1
        r[h]['pf'] += hs; r[h]['pa'] += as_; r[a]['pf'] += as_; r[a]['pa'] += hs
        for t, o, won in ((w, l, 1), (l, w, 0)):
            if conf_of[t] == conf_of[o]: r[t]['cw' if won else 'cl'] += 1
            if DIV_OF[t] == DIV_OF[o]: r[t]['dw' if won else 'dl'] += 1
    return r, h2h

def _pct(w, l): return w / (w + l) if (w + l) else 0.0
def _coin(t, salt): return int(hashlib.md5(f'{salt}:{t}'.encode()).hexdigest()[:8], 16)

def rank_conference(conf_teams, rec, h2h, conf_of, salt='x'):
    """Order a conference best -> worst. Returns list of teams."""
    rec_w = lambda t: rec[t]['w']
    # division winners (computed with the same logic minus the division-winner criterion)
    def raw_order(ts, use_div=True): return _order(ts, rec, h2h, conf_of, set(), salt, use_div)
    divs = collections.defaultdict(list)
    for t in conf_teams: divs[DIV_OF[t]].append(t)
    winners = {raw_order(ts, use_div=False)[0] for ts in divs.values()}
    ordered = _order(conf_teams, rec, h2h, conf_of, winners, salt, True, playoff_ref=sorted(conf_teams, key=lambda t: -rec[t]['w'])[:8])
    return ordered

def _vs(t, group, h2h):
    w = sum(h2h[(t, o)] for o in group if o != t); l = sum(h2h[(o, t)] for o in group if o != t); return _pct(w, l) if (w + l) else None

def _order(ts, rec, h2h, conf_of, div_winners, salt, use_div, playoff_ref=None):
    ts = list(ts); out = []; by = collections.defaultdict(list)
    for t in ts: by[rec[t]['w']].append(t)
    for w in sorted(by, reverse=True):
        grp = by[w]
        out += grp if len(grp) == 1 else _break(grp, rec, h2h, conf_of, div_winners, salt, use_div, playoff_ref)
    return out

def _break(grp, rec, h2h, conf_of, dw, salt, use_div, pref):
    if len(grp) == 1: return grp
    crits = []
    if len(grp) == 2:
        a, b = grp; crits.append(lambda t: _vs(t, grp, h2h))
        if use_div: crits.append(lambda t: 1 if t in dw else 0)
        if DIV_OF[a] == DIV_OF[b]: crits.append(lambda t: _pct(rec[t]['dw'], rec[t]['dl']))
    else:
        if use_div: crits.append(lambda t: 1 if t in dw else 0)
        crits.append(lambda t: _vs(t, grp, h2h))
        if len({DIV_OF[t] for t in grp}) == 1: crits.append(lambda t: _pct(rec[t]['dw'], rec[t]['dl']))
    crits.append(lambda t: _pct(rec[t]['cw'], rec[t]['cl']))
    if pref: crits.append(lambda t: _vs(t, [x for x in pref if x != t], h2h))
    crits.append(lambda t: (rec[t]['pf'] - rec[t]['pa']))
    for c in crits:
        vals = {t: c(t) for t in grp}
        if any(v is None for v in vals.values()) or len(set(vals.values())) == 1: continue
        res = []
        for v in sorted(set(vals.values()), reverse=True):
            sub = [t for t in grp if vals[t] == v]; res += sub if len(sub) == 1 else _break(sub, rec, h2h, conf_of, dw, salt, use_div, pref) if len(sub) < len(grp) else sorted(sub, key=lambda t: _coin(t, salt))
        return res
    return sorted(grp, key=lambda t: _coin(t, salt))
