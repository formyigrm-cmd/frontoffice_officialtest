"""Calibrate the hidden simulator so a simulated season reproduces the baseline: player per-game lines, team scoring/allowed, league totals.
Writes sim_adj / team_adj / sim_consts into private.db. Run: python -m engine.calibrate saves/dev [iterations]"""
import sys, os, sqlite3, random, collections, json, math
from .league import load, run_season, make_schedule
from .sim import C

def league_targets(base, teams):
    n = len(teams); t = collections.Counter()
    for ab, tm in teams.items():
        for p in tm.players:
            b = base.get(p.pid)
            if b: 
                for k in ('stl', 'blk', 'ast', 'reb', 'tov'): t[k] += (b.get(k) or 0) * b['gp'] / 82.0
    return {k: v / n for k, v in t.items()}

def metrics(tot, team_tot, teams):
    n = len(team_tot); g = sum(v['g'] for v in team_tot.values())
    per = lambda k: sum(v[k] for v in team_tot.values()) / g
    d = dict(ppg=per('pfor'), fga=per('fga'), tpa=per('tpa'), fta=per('fta'), fgp=per('fgm') / per('fga'), tpp=per('tpm') / per('tpa'), ftp=per('ftm') / per('fta'), orb=per('orb'),
             reb=per('reb'), ast=per('ast'), stl=per('stl'), blk=per('blk'), tov=per('tov'), pf=per('pf'), poss=per('poss'), ot=per('ot'))
    d['ts'] = d['ppg'] / (2 * (d['fga'] + 0.44 * d['fta'])); d['ftr'] = d['fta'] / d['fga']; d['tpar'] = d['tpa'] / d['fga']
    return d

WINS_PER_POINT = 2.8
def win_targets(save, meta):
    """Team scoring/allowed targets consistent with the owner's intended win totals (wins ~ 41 + 2.8 x margin). Defense-first teams absorb changes on the offensive side."""
    pri = sqlite3.connect(os.path.join(save, 'private.db')); tw = dict(pri.execute('select abbr, target_w from team_baseline'))
    defense = {a for a, k, v in pri.execute('select abbr,k,v from team_profile') if (k == 'coach_philosophy' and v == 'defense_first') or (k == 'defense_tag' and v == 'elite')}
    out = {}
    for a, m in meta.items():
        mov_t = (tw[a] - 41) / WINS_PER_POINT; delta = mov_t - (m['ppg'] - m['opp'])
        share_off = (0.8 if delta < 0 else 0.2) if a in defense else 0.5
        out[a] = (m['ppg'] + share_off * delta, m['opp'] - (1 - share_off) * delta)
    return out

def calibrate(save, iters=6, seed0=100, verbose=True):
    teams, meta, base = load(save, with_adj=False); tt = win_targets(save, meta)
    pscale = {p.pid: tt[ab][0] / meta[ab]['ppg'] for ab, t in teams.items() for p in t.players}
    adj = collections.defaultdict(lambda: dict(u=1.0, orb=1.0, drb=1.0, ast=1.0, stl=1.0, blk=1.0, tm=1.0, tov=1.0)); tadj = {a: [0.0, 0.0] for a in teams}
    games = make_schedule(meta, random.Random(7)); tgt = league_targets(base, teams)
    for it in range(iters):
        for ab, t in teams.items():
            t.off_adj, t.def_adj = tadj[ab]
            for p in t.players:
                a = adj[p.pid]; p.u = p.a['u'] * a['u']; p.orb = p.a['orb_w'] * a['orb']; p.drb = p.a['drb_w'] * a['drb']; p.ast_w = p.a['ast_w'] * a['ast']
                p.stl = p.a['stl_w'] * a['stl']; p.blk = p.a['blk_w'] * a['blk']; p.target = p.a['target_min'] * a['tm']; p.tov_r = p.a['tov_r'] * a['tov']
        tot, team_tot = run_season(teams, meta, seed=seed0 + it, games=games); m = metrics(tot, team_tot, teams)
        # --- global constants
        simtot = {k: m[k] for k in ('stl', 'blk', 'ast', 'reb', 'tov')}; G = {k: tgt[k] / simtot[k] for k in simtot}
        C['KS'] *= G['stl'] ** 0.8; C['KB'] *= G['blk'] ** 0.8; C['PA2'] = min(0.95, C['PA2'] * G['ast'] ** 0.8); C['PA3'] = min(0.97, C['PA3'] * G['ast'] ** 0.8)
        orbp = m['orb'] / (m['orb'] + (m['reb'] - m['orb'])); C['KD'] *= (orbp / 0.255) ** 1.2
        g_all = sum(v['g'] for v in team_tot.values()); pace_sim = m['poss']; pace_t = sum(x['pace'] for x in meta.values()) / len(meta); C['T_MULT'] *= (pace_sim / pace_t) ** 0.8
        # --- per player
        err = collections.defaultdict(list)
        for ab, t in teams.items():
            for p in t.players:
                b = base.get(p.pid); s = tot.get(p.pid)
                if not b or not s or not b.get('mpg') or b['mpg'] < 8: continue
                gp = s['gp']; a = adj[p.pid]; mins = s['min'] / gp
                a['tm'] = min(1.6, max(0.5, a['tm'] * (b['mpg'] / max(mins, 1.0)) ** 0.85))
                def pm(stat): return (s[stat] / gp) / max(mins, 1.0)
                for stat, key, glob in (('pts', 'u', 1.0), ('ast', 'ast', G['ast']), ('stl', 'stl', G['stl']), ('blk', 'blk', G['blk'])):
                    tb = (b.get(stat) or 0) * (pscale[p.pid] if stat == 'pts' else 1.0) / b['mpg']; sv = pm(stat)
                    if tb > 0.004 and sv > 0: a[key] = min(3.0, max(0.3, a[key] * (tb / sv / (glob if key != 'u' else 1.0)) ** 0.5))
                rb = (b.get('reb') or 0) / b['mpg']; sr = pm('reb')
                if rb > 0.02 and sr > 0: f = (rb / sr) ** 0.5; a['orb'] = min(3.0, max(0.3, a['orb'] * f)); a['drb'] = min(3.0, max(0.3, a['drb'] * f))
                tvb = (b.get('tov') or 0) / b['mpg']; tvs = pm('tov')
                if tvb > 0.004 and tvs > 0: a['tov'] = min(2.5, max(0.4, a['tov'] * (tvb / tvs) ** 0.5))
                err['pts'].append(abs(s['pts'] / gp - b['pts'] * pscale[p.pid])); err['min'].append(abs(mins - b['mpg'])); err['reb'].append(abs(s['reb'] / gp - b['reb'])); err['ast'].append(abs(s['ast'] / gp - b['ast']))
        # --- per team (points scored / allowed)
        terr = []
        for ab, t in teams.items():
            tc = team_tot[ab]; ppg, opp = tc['pfor'] / tc['g'], tc['pa'] / tc['g']; tm = meta[ab]
            tp, to = tt[ab]; tadj[ab][0] += (tp - ppg) / 190.0 * 0.7; tadj[ab][1] += (to - opp) / 190.0 * 0.7; terr.append((abs(ppg - tp), abs(opp - to)))
        if verbose:
            print(f"it{it}: ppg {m['ppg']:.1f} fg% {m['fgp']:.3f} 3p% {m['tpp']:.3f} 3PAr {m['tpar']:.2f} FTr {m['ftr']:.2f} TS {m['ts']:.3f} poss {m['poss']:.1f} orb {m['orb']:.1f} ast {m['ast']:.1f} stl {m['stl']:.1f} blk {m['blk']:.1f} tov {m['tov']:.1f} pf {m['pf']:.1f}"
                  f" | MAE pts {sum(err['pts'])/len(err['pts']):.2f} min {sum(err['min'])/len(err['min']):.2f} reb {sum(err['reb'])/len(err['reb']):.2f} ast {sum(err['ast'])/len(err['ast']):.2f} | team ppg MAE {sum(a for a,b in terr)/30:.2f} opp MAE {sum(b for a,b in terr)/30:.2f}")
    return adj, tadj, dict(C), m

def save_calibration(save, adj, tadj):
    pri = sqlite3.connect(os.path.join(save, 'private.db'))
    pri.executescript("DROP TABLE IF EXISTS sim_adj; DROP TABLE IF EXISTS team_adj; DROP TABLE IF EXISTS sim_consts; CREATE TABLE sim_adj(player_id TEXT, k TEXT, v REAL); CREATE TABLE team_adj(abbr TEXT, off REAL, def REAL); CREATE TABLE sim_consts(k TEXT, v REAL);")
    pri.executemany('INSERT INTO sim_adj VALUES(?,?,?)', [(pid, k, v) for pid, d in adj.items() for k, v in d.items()])
    pri.executemany('INSERT INTO team_adj VALUES(?,?,?)', [(a, o, d) for a, (o, d) in tadj.items()]); pri.executemany('INSERT INTO sim_consts VALUES(?,?)', list(C.items())); pri.commit(); pri.close()

if __name__ == '__main__':
    save = sys.argv[1]; iters = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    adj, tadj, consts, m = calibrate(save, iters); save_calibration(save, adj, tadj); print('saved', len(adj), 'players,', len(tadj), 'teams'); print({k: round(v, 3) for k, v in consts.items()})
