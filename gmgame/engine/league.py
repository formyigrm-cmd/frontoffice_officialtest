"""Load a save into simulator objects, build a schedule, run seasons. Reads private.db (hidden) — never imported by app/."""
import os, json, sqlite3, random, collections
from .attrs import derive, finish_def_imp
from .sim import P, T, simulate, C

def load(save, with_adj=True):
    pub = sqlite3.connect(os.path.join(save, 'public.db')); pri = sqlite3.connect(os.path.join(save, 'private.db'))
    teams_meta = {r[0]: dict(name=r[1], conf=r[2], seed=r[3], w=r[4], l=r[5], ppg=r[6], opp=r[7], pace=r[8], mov=r[9]) for r in pub.execute('select abbr,name,conf,seed,w,l,ppg,opp_ppg,pace,mov from teams')}
    ovr = dict(pri.execute('select player_id, ovr from ratings')); base = {pid: json.loads(j) for pid, j in pri.execute('select player_id, stats_json from baseline')}
    adj = collections.defaultdict(dict); tadj = {}
    if with_adj:
        if pri.execute("select 1 from sqlite_master where name='sim_adj'").fetchone():
            for pid, k, v in pri.execute('select player_id,k,v from sim_adj'): adj[pid][k] = v
            tadj = {a: (o, d) for a, o, d in pri.execute('select abbr,off,def from team_adj')}
            for k, v in pri.execute('select k,v from sim_consts'): C[k] = v
    rows = pub.execute("select id,name,pos,team,games_out from players where team not in ('RET','FA')").fetchall(); attrs = {}
    have = pri.execute("select 1 from sqlite_master where name='player_attrs'").fetchone() is not None
    stored = {pid: json.loads(j) for pid, j in pri.execute('select player_id, attrs from player_attrs')} if have else {}
    need_def = []
    for pid, name, pos, team, out in rows:
        if pid in stored: a = stored[pid]; a['ovr'] = ovr[pid]; a['pos'] = pos
        else: a = derive(pid, pos, ovr[pid], base.get(pid), teams_meta[team]['pace']); need_def.append(a)
        a['name'] = name; a['team'] = team; a['out'] = out; attrs[pid] = a
    if need_def: finish_def_imp(need_def)
    teams = {}
    for abbr, m in teams_meta.items():
        al = [a for a in attrs.values() if a['team'] == abbr]
        tot = sum(a['target_min'] for a in al)
        if tot > 0:                                  # scale rotation minutes so a team plays exactly 240; no one above 38
            for _ in range(4):
                f = 240.0 / sum(a['target_min'] for a in al)
                for a in al: a['target_min'] = min(38.0, a['target_min'] * f) if a['target_min'] > 0 else 0.0
        players = [P(a, adj.get(a['pid'], {})) for a in al]
        o, d = tadj.get(abbr, (0.0, 0.0)); teams[abbr] = T(abbr, players, m['pace'], o, d)
    return teams, teams_meta, base

def make_schedule(teams_meta, rng):
    """82-game balanced schedule (no dates yet): 4 games vs 10 conf teams, 3 vs 4 conf teams, 2 vs each of the 15 other-conf teams."""
    games = []; conf = {c: sorted(a for a, m in teams_meta.items() if m['conf'] == c) for c in ('East', 'West')}
    for c, lst in conf.items():
        n = len(lst)
        for i in range(n):
            for j in range(i + 1, n):
                dist = (j - i) % n; dist = min(dist, n - dist)
                a, b = lst[i], lst[j]
                if dist <= 2:
                    # 3-game pair: the team that is "behind" in the circulant hosts twice
                    host = lst[i] if (j - i) % n in (1, 2) else lst[j]; other = b if host == a else a
                    games += [(host, other), (host, other), (other, host)]
                else: games += [(a, b), (a, b), (b, a), (b, a)]
    for a in conf['East']:
        for b in conf['West']: games += [(a, b), (b, a)]
    rng.shuffle(games); return games

def run_season(teams, teams_meta, seed=1, games=None, progress=None):
    rng = random.Random(seed); games = games or make_schedule(teams_meta, rng)
    tot = collections.defaultdict(lambda: collections.Counter()); team_tot = collections.defaultdict(collections.Counter)
    for gi, (h, a) in enumerate(games):
        box = simulate(teams[h], teams[a], rng); sa, sh = box['score']
        for ab, own, opp, rows in ((a, sa, sh, box['teams'][0]), (h, sh, sa, box['teams'][1])):
            tc = team_tot[ab]; tc['g'] += 1; tc['w'] += own > opp; tc['pfor'] += own; tc['pa'] += opp; tc['poss'] += box['poss'][0 if ab == a else 1]; tc['ot'] += box['ot'] > 0
            for r in rows:
                pc = tot[r['pid']]; pc['gp'] += 1
                for k, v in r.items():
                    if k != 'pid': pc[k] += v
                for k in ('fgm', 'fga', 'tpm', 'tpa', 'ftm', 'fta', 'reb', 'orb', 'ast', 'stl', 'blk', 'tov', 'pf'): tc[k] += r[k]
        if progress and gi % 200 == 0: progress(gi, len(games))
    return tot, team_tot
