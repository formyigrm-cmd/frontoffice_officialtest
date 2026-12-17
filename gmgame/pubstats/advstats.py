"""Advanced statistics computed ONLY from public tables (box, sched, oncourt_season, clutch_season, lineup_season, shot_zones). No hidden data.
Formulas follow the standard published definitions (TS%, eFG%, USG%, rebound/assist/steal/block/turnover rates, Hollinger PER, Game Score). Win Shares and BPM are house models (labelled)."""
import collections, math
STAT_KINDS = ('reg', 'cup_group', 'cup_qf', 'cup_sf', 'playin'); PO_KINDS = ('playoff',)
F = ('min', 'pts', 'fgm', 'fga', 'tpm', 'tpa', 'ftm', 'fta', 'reb', 'orb', 'ast', 'stl', 'blk', 'tov', 'pf')

def collect(pub, season, phase='reg'):
    kinds = STAT_KINDS if phase == 'reg' else PO_KINDS; ph = ','.join('?' * len(kinds))
    players = collections.defaultdict(collections.Counter); team = collections.defaultdict(collections.Counter); opp = collections.defaultdict(collections.Counter); team_of = {}; wins = collections.Counter(); games = collections.Counter(); tsec = collections.Counter()
    gtot = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    for r in pub.execute(f"select b.*, s.ot, s.hs, s.as_, s.home, s.away from box b join sched s on s.id=b.game_id where s.season=? and s.kind in ({ph}) and s.status='final'", (season,) + tuple(kinds)):
        pc = players[(r['pid'], r['team'])]; pc['gp'] += 1
        for k in F: pc[k] += r[k]
        tc = gtot[r['game_id']][r['team']]
        for k in F: tc[k] += r[k]
        team_of[r['pid']] = r['team']
    gm = {r['id']: r for r in pub.execute(f"select id, home, away, hs, as_, ot from sched where season=? and kind in ({ph}) and status='final'", (season,) + tuple(kinds))}
    for gid, g in gm.items():
        for t, o, own, other in ((g['home'], g['away'], g['hs'], g['as_']), (g['away'], g['home'], g['as_'], g['hs'])):
            games[t] += 1; wins[t] += own > other; tsec[t] += 2880 + 300 * g['ot']
            for k in F: team[t][k] += gtot[gid][t][k]; opp[t][k] += gtot[gid][o][k]
            team[t]['pf_pts'] += own; opp[t]['pf_pts'] += other
    return dict(players=players, team=team, opp=opp, games=games, wins=wins, tsec=tsec, team_of=team_of)

def _poss(t, o): return 0.5 * ((t['fga'] + 0.4 * t['fta'] - 1.07 * (t['orb'] / max(1, t['orb'] + (o['reb'] - o['orb']))) * (t['fga'] - t['fgm']) + t['tov']) + (o['fga'] + 0.4 * o['fta'] - 1.07 * (o['orb'] / max(1, o['orb'] + (t['reb'] - t['orb']))) * (o['fga'] - o['fgm']) + o['tov']))

def compute(pub, season, phase='reg', min_gp=1):
    d = collect(pub, season, phase); P, TM, OP = d['players'], d['team'], d['opp']; lg = collections.Counter(); lgo = collections.Counter()
    for t in TM:
        for k in F: lg[k] += TM[t][k]
        lg['pts'] = lg['pts']
    G = sum(d['games'].values()) / 2 or 1; lgpace = 0.0; pace = {}
    for t in TM:
        poss = _poss(TM[t], OP[t]); pace[t] = 48 * poss / (d['tsec'][t] / 60 / 5) if d['tsec'][t] else 100.0
    lgpace = sum(pace.values()) / max(1, len(pace)); lg_ppp = lg['pts'] / max(1, sum(_poss(TM[t], OP[t]) for t in TM))
    lg_fg, lg_ft, lg_ast, lg_pf, lg_fta, lg_fga, lg_orb, lg_tov, lg_trb, lg_pts = (lg[k] for k in ('fgm', 'ftm', 'ast', 'pf', 'fta', 'fga', 'orb', 'tov', 'reb', 'pts'))
    factor = (2 / 3) - (0.5 * (lg_ast / lg_fg)) / (2 * (lg_fg / lg_ft)); vop = lg_pts / (lg_fga - lg_orb + lg_tov + 0.44 * lg_fta); drbp = (lg_trb - lg_orb) / lg_trb
    rows = {}
    for (pid, t), c in P.items():
        mp = c['min']
        if mp <= 0 or c['gp'] < min_gp: continue
        tm, op = TM[t], OP[t]; tmp = d['tsec'][t] / 60.0   # tmp = team minutes / 5
        fg, fga, ft, fta, tp = c['fgm'], c['fga'], c['ftm'], c['fta'], c['tpm']
        r = dict(pid=pid, team=t, gp=c['gp'], min=mp, mpg=mp / c['gp'])
        r['ts'] = 100 * c['pts'] / (2 * (fga + 0.44 * fta)) if (fga + fta) else None; r['efg'] = 100 * (fg + 0.5 * tp) / fga if fga else None
        r['tpar'] = 100 * c['tpa'] / fga if fga else None; r['ftr'] = 100 * fta / fga if fga else None
        r['usg'] = 100 * ((fga + 0.44 * fta + c['tov']) * tmp) / (mp * (tm['fga'] + 0.44 * tm['fta'] + tm['tov'])) if mp else None
        tm_drb, op_drb = tm['reb'] - tm['orb'], op['reb'] - op['orb']
        r['orb_pct'] = 100 * (c['orb'] * tmp) / (mp * (tm['orb'] + op_drb)); r['drb_pct'] = 100 * ((c['reb'] - c['orb']) * tmp) / (mp * (tm_drb + op['orb'])); r['trb_pct'] = 100 * (c['reb'] * tmp) / (mp * (tm['reb'] + op['reb']))
        r['ast_pct'] = 100 * c['ast'] / (((mp / tmp) * tm['fgm']) - fg) if ((mp / tmp) * tm['fgm'] - fg) > 0 else None
        opp_poss = _poss(op, tm); r['stl_pct'] = 100 * (c['stl'] * tmp) / (mp * opp_poss); r['blk_pct'] = 100 * (c['blk'] * tmp) / (mp * (op['fga'] - op['tpa'])) if (op['fga'] - op['tpa']) else None
        r['tov_pct'] = 100 * c['tov'] / (fga + 0.44 * fta + c['tov']) if (fga + fta + c['tov']) else None
        r['gmsc'] = (c['pts'] + 0.4 * fg - 0.7 * fga - 0.4 * (fta - ft) + 0.7 * c['orb'] + 0.3 * (c['reb'] - c['orb']) + c['stl'] + 0.7 * c['ast'] + 0.7 * c['blk'] - 0.4 * c['pf'] - c['tov']) / c['gp']
        ratio = tm['ast'] / tm['fgm']
        uper = (1 / mp) * (tp + (2 / 3) * c['ast'] + (2 - factor * ratio) * fg + ft * 0.5 * (1 + (1 - ratio) + (2 / 3) * ratio) - vop * c['tov'] - vop * drbp * (fga - fg) - vop * 0.44 * (0.44 + (0.56 * drbp)) * (fta - ft) + vop * (1 - drbp) * (c['reb'] - c['orb']) + vop * drbp * c['orb'] + vop * c['stl'] + vop * drbp * c['blk'] - c['pf'] * ((lg_ft / lg_pf) - 0.44 * (lg_fta / lg_pf) * vop))
        r['uper'] = uper * (lgpace / pace[t]); rows[(pid, t)] = r
    tot_min = sum(r['min'] for r in rows.values()); lg_aper = sum(r['uper'] * r['min'] for r in rows.values()) / tot_min if tot_min else 1.0
    for r in rows.values(): r['per'] = r['uper'] * (15.0 / lg_aper)
    # on/off from the lineup replay tables
    on = {(r['pid']): r for r in pub.execute("select * from oncourt_season where season=? and phase=?", (season, phase))}
    for (pid, t), r in rows.items():
        o = on.get(pid)
        if not o or not o['sec']: continue
        tm_pf = TM[t]['pf_pts']; tm_pa = OP[t]['pf_pts']; tm_sec = d['tsec'][t]; off_sec = tm_sec - o['sec']
        r['on_net48'] = (o['pf'] - o['pa']) / o['sec'] * 2880; r['off_net48'] = ((tm_pf - o['pf']) - (tm_pa - o['pa'])) / off_sec * 2880 if off_sec > 600 else None
        r['on_off'] = None if r['off_net48'] is None else r['on_net48'] - r['off_net48']
        pace_t = pace[t]; poss_on = o['sec'] / 2880 * pace_t; r['on_ortg'] = 100 * o['pf'] / poss_on; r['on_drtg'] = 100 * o['pa'] / poss_on
    # BPM (house model): ridge regression of on-court net per 100 on box rates, fit within the season, then VORP
    fit = [r for r in rows.values() if 'on_net48' in r and r['min'] >= 400]
    if len(fit) >= 40:
        import numpy as np
        def feat(r): m = r['min']; c = P[(r['pid'], r['team'])]; return [100 * c[k] / m * 0.48 * 0 + 100 * c[k] / (r['min'] / 48 * 1.0) / 100 for k in ('pts', 'reb', 'ast', 'stl', 'blk', 'tov')] + [r['ts'] or 0, r['usg'] or 0]
        X = np.array([feat(r) for r in fit]); y = np.array([r['on_net48'] * 100 / pace[r['team']] for r in fit]); w = np.array([r['min'] for r in fit]) ** 0.5
        mu, sd = X.mean(0), X.std(0) + 1e-9; Z = (X - mu) / sd; A = np.c_[Z, np.ones(len(Z))] * w[:, None]; lam = 25.0; R = np.eye(A.shape[1]) * lam; R[-1, -1] = 0
        beta = np.linalg.solve(A.T @ A + R, A.T @ (y * w)); pred = np.c_[(np.array([feat(r) for r in rows.values()]) - mu) / sd, np.ones(len(rows))] @ beta
        mins = np.array([r['min'] for r in rows.values()]); pred = pred - np.average(pred, weights=mins); big = mins >= 1000; sd_big = np.sqrt(np.average(pred[big] ** 2, weights=mins[big])) or 1.0; pred = pred * (3.0 / sd_big)
        for r, bp in zip(rows.values(), pred): r['bpm'] = float(bp)
        byt = collections.defaultdict(list)
        for r in rows.values(): byt[r['team']].append(r)
        for t, lst in byt.items():                                                      # team adjustment so player values add up to the team's actual margin
            poss_t = _poss(TM[t], OP[t]); net100 = 100 * (TM[t]['pf_pts'] - OP[t]['pf_pts']) / poss_t; est = 5 * sum(r['bpm'] * r['min'] for r in lst) / sum(r['min'] for r in lst); adj = (net100 - est) / 5
            for r in lst: r['bpm'] += adj
        for r in rows.values(): r['vorp'] = float((r['bpm'] + 2.0) * (r['min'] / (d['tsec'][r['team']] / 60.0)) * (d['games'][r['team']] / 82.0))
    # Win Shares (house model): marginal offense + marginal defense, scaled so each team's total equals its wins
    byteam = collections.defaultdict(list)
    for r in rows.values(): byteam[r['team']].append(r)
    for t, lst in byteam.items():
        mpw = 0.32 * (TM[t]['pf_pts'] / max(1, d['games'][t])) * (pace[t] / lgpace) ; poss_t = _poss(TM[t], OP[t]); marg_def = 1.08 * lg_ppp * _poss(OP[t], TM[t]) - OP[t]['pf_pts']
        d_act = {r['pid']: (P[(r['pid'], t)]['stl'] + 1.3 * P[(r['pid'], t)]['blk'] + 0.35 * (P[(r['pid'], t)]['reb'] - P[(r['pid'], t)]['orb'])) / r['min'] for r in lst}; md = sum(d_act.values()) / max(1, len(d_act)) or 1; wts = {r['pid']: r['min'] * (0.4 + 1.2 * d_act[r['pid']] / md) for r in lst}; sw = sum(wts.values()) or 1
        for r in lst:
            c = P[(r['pid'], t)]; poss_used = c['fga'] + 0.44 * c['fta'] + c['tov'] + 0.3 * c['ast']; prod = c['pts'] + 1.1 * c['ast'] + 0.9 * c['orb'] + 1.0 * c['stl']
            r['ows_raw'] = (prod - 0.92 * lg_ppp * poss_used) / mpw; r['dws_raw'] = marg_def * (wts[r['pid']] / sw) / mpw
        raw = sum(r['ows_raw'] + r['dws_raw'] for r in lst); W = d['wins'][t]; tmin = sum(r['min'] for r in lst) or 1       # leftover (positive or negative) is shared by minutes so every team's total equals its wins
        for r in lst:
            share = (W - raw) * r['min'] / tmin; r['ows'] = r['ows_raw'] + share * 0.5; r['dws'] = r['dws_raw'] + share * 0.5
            if r['dws'] < 0: r['ows'] += r['dws']; r['dws'] = 0.0                                     # defensive win shares cannot be negative; the difference moves to offense
            r['ws'] = r['ows'] + r['dws']; r['ws48'] = r['ws'] / r['min'] * 48
    return rows, dict(pace=pace, lg_pace=lgpace, lg_ppp=lg_ppp, games=dict(d['games']), wins=dict(d['wins']))

def clutch(pub, season, phase='reg'): return {r['pid']: dict(r) for r in pub.execute('select * from clutch_season where season=? and phase=?', (season, phase))}
def zones(pub, season, pid, phase='reg'):
    out = {}; tot = 0
    for r in pub.execute('select zone, fga, fgm from shot_zones where season=? and phase=? and pid=?', (season, phase, pid)): out[r['zone']] = dict(fga=r['fga'], fgm=r['fgm'], pct=(100 * r['fgm'] / r['fga']) if r['fga'] else None); tot += r['fga']
    for z in out.values(): z['freq'] = 100 * z['fga'] / tot if tot else 0
    return out
