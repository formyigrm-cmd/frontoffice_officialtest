"""Turns the sim's event stream into (1) the plain-English play-by-play feed, (2) key moments (game winners, buzzer-beaters, runs, comebacks) and (3) lineup / on-off / clutch analytics.
Event tuple: (period, seconds_left, kind, team_idx, pid, payload). team_idx 0 = away, 1 = home. Uses only public information."""
import collections

def clock(sec): return f'{sec // 60}:{sec % 60:02d}'
def period_name(q): return f'Q{q + 1}' if q < 4 else f'OT{q - 3}'

def shot_phrase(dist, v, made, rnd):
    if v == 3: return f'{dist:.0f}-foot three-pointer' if dist < 28 else f'{dist:.0f}-foot deep three'
    if dist < 2.5: return rnd(['dunk', 'layup', 'finger roll', 'driving layup', 'putback'])
    if dist < 5: return rnd(['layup', 'driving layup', 'floater', 'hook shot'])
    if dist < 10: return rnd(['floater', 'turnaround jumper', 'pull-up jumper', f'{dist:.0f}-foot jumper'])
    return rnd([f'{dist:.0f}-foot jumper', f'{dist:.0f}-foot pull-up', f'{dist:.0f}-foot fadeaway'])

def simple_pbp(ev, names, abbr, seed=0):
    """names: pid -> 'First Last'; abbr: (away, home). Returns list of dict(q, clock, text, score) — a feed, not a broadcast."""
    import random; rng = random.Random(seed); rnd = lambda xs: xs[rng.randrange(len(xs))]
    out = []; sc = [0, 0]; last = None
    for q, t, kind, ti, pid, pl in ev:
        text = None; scoring = False
        if kind == 'period': text = f'Start of {period_name(q)}.' if q < 4 else f'Start of overtime ({period_name(q)}).'
        elif kind == 'fg':
            v, made, dist, ap, bp, rp, roff = pl; who = names[pid]; ph = shot_phrase(dist, v, made, rnd)
            if made: sc[ti] += v; text = f'{who} makes a {ph}' + (f' ({names[ap]} assists)' if ap else '') + '.'; scoring = True
            else: text = f'{who} misses a {ph}' + (f', blocked by {names[bp]}' if bp else '') + (f'. {names[rp]} grabs the offensive rebound.' if rp and roff else f'. {names[rp]} rebounds.' if rp else '.')
        elif kind == 'ft':
            n, made, why, fp = pl; sc[ti] += made; scoring = made > 0; who = names[pid]
            text = {'technical': f'{who} {"makes" if made else "misses"} the technical free throw.', 'and1': f'{who} {"makes" if made else "misses"} the and-one free throw.'}.get(why, f'{who} makes {made} of {n} free throws.')
        elif kind == 'tov': text = f'{names[pid]} turns it over' + (f' ({names[pl]} steals).' if pl else '.')
        elif kind == 'reb': text = f'{names[pid]} {"grabs the offensive rebound" if pl else "rebounds"} after the missed free throw.'
        elif kind == 'foul':
            if pl == 'intentional': text = f'{names[pid]} commits an intentional foul.'
            elif pl == 'shooting': text = f'Shooting foul on {names[pid]}.'
            else: text = f'Foul on {names[pid]}.'
        elif kind == 'technical': text = f'Technical foul on {names[pid]}.' + (' He is ejected.' if pl == 'ejected' else '')
        elif kind == 'final': text = f'Final: {abbr[0]} {pl[0]}, {abbr[1]} {pl[1]}.'
        if text is None: continue
        if scoring or kind == 'final': text += f' {abbr[0]} {sc[0]}, {abbr[1]} {sc[1]}.' if kind != 'final' else ''
        out.append(dict(q=q, clock=clock(t), text=text, score=(sc[0], sc[1]), team=ti, pid=pid, kind=kind))
    return out

def scoring_plays(ev):
    """Yield (index, period, left, team, pid, points) for every scoring action."""
    for i, (q, t, kind, ti, pid, pl) in enumerate(ev):
        if kind == 'fg' and pl[1]: yield i, q, t, ti, pid, pl[0]
        elif kind == 'ft' and pl[1]: yield i, q, t, ti, pid, pl[1]

def moments(ev, names, abbr):
    """Key moments for the news/social feeds."""
    res = []; sc = [0, 0]; lead_changes = ties = 0; prev_leader = None; maxlead = [0, 0]; plays = []
    lead_hist = []
    for i, q, t, ti, pid, pts in scoring_plays(ev):
        sc[ti] += pts; ld = 0 if sc[0] == sc[1] else (1 if sc[1] > sc[0] else -1)
        if ld == 0: ties += 1
        elif prev_leader is not None and ld != prev_leader and prev_leader != 0: lead_changes += 1
        if ld != 0: prev_leader = ld
        elif ld == 0 and prev_leader is not None: prev_leader = 0
        maxlead[0] = max(maxlead[0], sc[0] - sc[1]); maxlead[1] = max(maxlead[1], sc[1] - sc[0]); plays.append((q, t, ti, pid, pts, sc[0], sc[1])); lead_hist.append((q, t, sc[0] - sc[1]))
    final = ev[-1][5] if ev and ev[-1][2] == 'final' else tuple(sc); win = 1 if final[1] > final[0] else 0; lastq = ev[-1][0] if ev else 3
    # game winner: the last play after which the winner leads for good, if it came late
    for k in range(len(plays) - 1, -1, -1):
        q, t, ti, pid, pts, a, h = plays[k]; before = (a - pts, h) if ti == 0 else (a, h - pts); lead_before = (before[1] - before[0]) if win else (before[0] - before[1])
        if lead_before > 0: continue
        if ti == win and lead_before <= 0 and (a > h if win == 0 else h > a) is False: pass
        if ti == win and ((h - a) > 0 if win else (a - h) > 0):
            if q == lastq and t <= 30 and (lead_before <= 0):
                res.append(dict(kind='buzzer_beater' if t <= 2 and q >= 3 else 'game_winner', pid=pid, team=ti, t=t, q=q, pts=pts, margin=abs(h - a), seconds_left=t))
            break
        break
    run = best = 0; run_team = None; best_run = (0, None, 0)
    for q, t, ti, pid, pts, a, h in plays:
        if ti == run_team: run += pts
        else: run_team, run = ti, pts
        if run > best_run[0]: best_run = (run, ti, q)
    if best_run[0] >= 14: res.append(dict(kind='big_run', team=best_run[1], run=best_run[0], q=best_run[2]))
    comeback = 0
    for who in (0, 1):
        deficit = max([(-d if who == 1 else d) * -1 for q, t, d in lead_hist] + [0])
        deficit = max([(-(d) if who == 0 else d) for q, t, d in lead_hist] + [0]) if True else 0
        if who == win and deficit >= 15: comeback = max(comeback, deficit)
    if comeback: res.append(dict(kind='comeback', team=win, deficit=comeback))
    res.append(dict(kind='flow', lead_changes=lead_changes, ties=ties, largest_lead=maxlead, ot=max(0, lastq - 3)))
    for q, t, kind, ti, pid, pl in ev:
        if kind == 'technical' and pl == 'ejected': res.append(dict(kind='ejection', pid=pid, team=ti, q=q, t=t))
    return res

# ---------- lineup / on-off / clutch replay ----------
def replay(ev):
    """Replay the event stream. Returns dict with per-player on-court seconds/plus-minus, 5-man lineup stints, and clutch lines.
    Clutch = last five minutes of the 4th quarter or overtime with the score within five points (the league's definition)."""
    on = [set(), set()]; secs = collections.Counter(); pm = collections.Counter(); pfor = collections.Counter(); pagn = collections.Counter(); lineups = collections.defaultdict(lambda: collections.Counter())
    clutch = collections.defaultdict(collections.Counter); cur = None; sc = [0, 0]; per = 0
    def tick(q, t):
        nonlocal cur
        if cur is None or cur[0] != q: cur = (q, t); return
        dt = cur[1] - t
        if dt > 0:
            clutch_now = (q >= 3 and cur[1] <= 300 and abs(sc[0] - sc[1]) <= 5)
            for ti in (0, 1):
                key = (ti, tuple(sorted(on[ti])))
                if len(on[ti]) == 5: lineups[key]['sec'] += dt
                for p in on[ti]:
                    secs[p] += dt
                    if clutch_now: clutch[p]['sec'] += dt
        cur = (q, t)
    for q, t, kind, ti, pid, pl in ev:
        if kind == 'period':
            if cur is not None and cur[0] != q: tick(cur[0], 0)
            cur = (q, t); continue
        if kind == 'final': tick(q, 0); break
        tick(q, t)
        if kind == 'lineup': on[ti] = set(pl)
        elif kind == 'sub':
            ins, outs = pl; on[ti] -= set(outs); on[ti] |= set(ins)
        elif kind in ('fg', 'ft'):
            pts = (pl[0] if pl[1] else 0) if kind == 'fg' else pl[1]
            if pts:
                clutch_now = (q >= 3 and t <= 300 and abs(sc[0] - sc[1]) <= 5)
                sc[ti] += pts
                for p in on[ti]: pm[p] += pts; pfor[p] += pts
                for p in on[1 - ti]: pm[p] -= pts; pagn[p] += pts
                for tt in (0, 1):
                    k = (tt, tuple(sorted(on[tt]))); lineups[k]['pf' if tt == ti else 'pa'] += pts
                if clutch_now:
                    clutch[pid]['pts'] += pts
    # clutch shooting lines need the same window; recompute simple counting pass
    sc = [0, 0]
    for q, t, kind, ti, pid, pl in ev:
        if kind in ('fg', 'ft'):
            pts = (pl[0] if pl[1] else 0) if kind == 'fg' else pl[1]; window = (q >= 3 and t <= 300 and abs(sc[0] - sc[1]) <= 5)
            if window:
                c = clutch[pid]
                if kind == 'fg':
                    c['fga'] += 1; c['fgm'] += int(pl[1]); c['tpa'] += int(pl[0] == 3); c['tpm'] += int(pl[0] == 3 and pl[1])
                    if pl[1] and pl[3]: clutch[pl[3]]['ast'] += 1
                    if pl[4]: clutch[pl[4]]['blk'] += 1
                    if pl[5]: clutch[pl[5]]['reb'] += 1
                else: c['fta'] += pl[0]; c['ftm'] += pl[1]
            sc[ti] += pts
        elif kind == 'tov' and q >= 3 and t <= 300 and abs(sc[0] - sc[1]) <= 5:
            clutch[pid]['tov'] += 1
            if pl: clutch[pl]['stl'] += 1
    return dict(secs=secs, pm=pm, pfor=pfor, pagn=pagn, lineups=lineups, clutch=clutch)
