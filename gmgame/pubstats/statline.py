"""Statline: natural-language stat questions answered from public tables. Rule-based intents with entity linking for players, teams and stats."""
import re, sqlite3, collections
STATS = {'points': 'pts', 'point': 'pts', 'scoring': 'pts', 'rebounds': 'reb', 'rebound': 'reb', 'boards': 'reb', 'assists': 'ast', 'assist': 'ast', 'steals': 'stl', 'steal': 'stl', 'blocks': 'blk', 'block': 'blk', 'turnovers': 'tov',
         'threes': 'tpm', 'three-pointers': 'tpm', '3-pointers': 'tpm', '3s': 'tpm', 'minutes': 'min', 'free throws': 'ftm'}
LABEL = {'pts': 'points', 'reb': 'rebounds', 'ast': 'assists', 'stl': 'steals', 'blk': 'blocks', 'tov': 'turnovers', 'tpm': 'three-pointers', 'min': 'minutes', 'ftm': 'free throws'}
REG = "s.kind in ('reg','cup_group','cup_qf','cup_sf','playin')"

class Statline:
    def __init__(self, pub, season):
        self.pub, self.season = pub, season; pub.row_factory = sqlite3.Row
        self.players = {r['id']: r['name'] for r in pub.execute('select id, name from players')}; self.teams = {}
        for r in pub.execute('select abbr, name from teams'):
            nick = r['name'].split(' ')[-1] if r['name'] not in ('Portland Trail Blazers',) else 'Trail Blazers'; city = r['name'][:len(r['name']) - len(nick)].strip()
            for key in (r['abbr'].lower(), nick.lower(), city.lower(), r['name'].lower()): self.teams.setdefault(key, r['abbr'])
        self.last = collections.defaultdict(list)
        for pid, nm in self.players.items(): self.last[nm.split(' ')[-1].lower()].append(pid)
    # ---- entity linking ----
    def find_player(self, q):
        ql = q.lower(); best = None
        for pid, nm in self.players.items():
            if nm.lower() in ql: best = pid if best is None or len(nm) > len(self.players[best]) else best
        if best: return best
        for tok in re.findall(r"[a-zà-ž'\.\-]+", ql):
            c = self.last.get(tok)
            if c and len(c) == 1: return c[0]
        return None
    def find_team(self, q):
        ql = q.lower(); hits = []
        for key, ab in sorted(self.teams.items(), key=lambda kv: -len(kv[0])):
            if re.search(r'\b' + re.escape(key) + r'\b', ql) and ab not in [h for h in hits]: hits.append(ab)
        return hits
    def find_stat(self, q):
        ql = q.lower()
        for k in sorted(STATS, key=lambda x: -len(x)):
            if re.search(r'\b' + re.escape(k) + r'\b', ql): return STATS[k]
        return None
    # ---- answers ----
    def answer(self, q):
        ql = q.strip().lower().rstrip('?'); pid = self.find_player(q); teams = self.find_team(q); stat = self.find_stat(q)
        n = re.search(r'\b(?:top|best)\s+(\d+)', ql); top_n = int(n.group(1)) if n else 5
        if re.search(r'(triple[- ]doubles?)', ql): return self.triple_doubles(top_n)
        if pid and re.search(r'career high|highest scoring game|best game|most .* in a game|high', ql): return self.career_high(pid, stat or 'pts')
        if pid and teams and re.search(r'\bvs\b|against|versus', ql): return self.vs_team(pid, teams[-1], stat)
        if not pid and re.search(r'(leads?|leader|most|top|best|highest)', ql) and stat:
            if re.search(r'in a (single )?game', ql): return self.game_high(stat)
            return self.leaders(stat, top_n, 'total' if re.search(r'\bmost\b|total', ql) else 'avg')
        if len(teams) >= 2 and re.search(r'\bvs\b|against|versus|head[- ]to[- ]head|beat', ql): return self.team_vs(teams[0], teams[1])
        if pid and (stat or re.search(r'stats|averag|season|line|how is|how many', ql)): return self.player_line(pid, stat)
        if teams and re.search(r'record|last \d+|games|standing|how are|how is|streak', ql): return self.team_card(teams[0], ql)
        if pid: return self.player_line(pid, None)
        if teams: return self.team_card(teams[0], ql)
        return dict(ok=False, title='I could not find that', big='Try: "Who leads the league in points?", "Cameron Fuller averages", "Knicks record", "most rebounds in a game".', rows=[])
    def player_line(self, pid, stat):
        r = self.pub.execute(f"select count(*) gp, sum(min) mn, sum(pts) pts, sum(reb) reb, sum(ast) ast, sum(stl) stl, sum(blk) blk, sum(tov) tov, sum(tpm) tpm, sum(fgm) fgm, sum(fga) fga, sum(ftm) ftm, sum(fta) fta from box b join sched s on s.id=b.game_id where b.pid=? and s.season=? and {REG}", (pid, self.season)).fetchone()
        nm = self.players[pid]
        if not r['gp']: return dict(ok=True, title=nm, big='No games yet this season.', rows=[])
        gp = r['gp']; line = dict(PTS=r['pts'] / gp, REB=r['reb'] / gp, AST=r['ast'] / gp, STL=r['stl'] / gp, BLK=r['blk'] / gp, TOV=r['tov'] / gp, MIN=r['mn'] / gp)
        fg = 100 * r['fgm'] / r['fga'] if r['fga'] else 0; ts = 100 * r['pts'] / (2 * (r['fga'] + 0.44 * r['fta'])) if (r['fga'] + r['fta']) else 0
        if stat:
            key = {'pts': 'PTS', 'reb': 'REB', 'ast': 'AST', 'stl': 'STL', 'blk': 'BLK', 'tov': 'TOV', 'min': 'MIN'}.get(stat)
            if stat == 'tpm': return dict(ok=True, title=f'{nm}: three-pointers', big=f"{r['tpm']} total ({r['tpm'] / gp:.1f} per game)", rows=[])
            if key: return dict(ok=True, title=f'{nm}: {LABEL[stat]}', big=f"{line[key]:.1f} per game", sub=f"{r['pts'] if stat == 'pts' else r[stat] if stat in r.keys() else ''} total in {gp} games", rows=[])
        return dict(ok=True, title=f'{nm}: {self.season}', big=f"{line['PTS']:.1f} / {line['REB']:.1f} / {line['AST']:.1f}", sub=f'{gp} games · {fg:.1f} FG% · {ts:.1f} TS%', rows=[[k, f'{v:.1f}'] for k, v in line.items()])
    def leaders(self, stat, n, mode):
        col = 'tpm' if stat == 'tpm' else stat
        if mode == 'total': sql = f"select b.pid, sum(b.{col}) v, count(*) gp from box b join sched s on s.id=b.game_id where s.season=? and {REG} group by b.pid order by v desc limit ?"
        else: sql = f"select b.pid, 1.0*sum(b.{col})/count(*) v, count(*) gp from box b join sched s on s.id=b.game_id where s.season=? and {REG} group by b.pid having gp>=(select max(c) from (select count(*) c from sched where season=? and {REG} group by home))*0.5 and sum(b.min)/count(*)>=15 order by v desc limit ?"
        args = (self.season, n) if mode == 'total' else (self.season, self.season, n); rows = [dict(r) for r in self.pub.execute(sql, args)]
        if not rows: return dict(ok=True, title='No data yet', big='', rows=[])
        t = self.pub.execute('select team from players where id=?', (rows[0]['pid'],)).fetchone()[0]
        return dict(ok=True, title=f"{'Total' if mode == 'total' else 'Per-game'} {LABEL[stat]} leaders, {self.season}", big=f"{self.players[rows[0]['pid']]} ({t}): {rows[0]['v']:.1f}" if mode != 'total' else f"{self.players[rows[0]['pid']]} ({t}): {int(rows[0]['v'])}", rows=[[i + 1, self.players[r['pid']], f"{r['v']:.1f}" if mode != 'total' else int(r['v'])] for i, r in enumerate(rows)])
    def game_high(self, stat):
        rows = self.pub.execute(f"select b.pid, b.{stat} v, s.date, s.home, s.away, b.team from box b join sched s on s.id=b.game_id where s.season=? and {REG} order by v desc limit 5", (self.season,)).fetchall()
        r0 = rows[0]; opp = r0['away'] if r0['team'] == r0['home'] else r0['home']
        return dict(ok=True, title=f'Most {LABEL[stat]} in a game, {self.season}', big=f"{self.players[r0['pid']]}: {r0['v']} vs {opp} on {r0['date']}", rows=[[i + 1, self.players[r['pid']], r['v'], r['date']] for i, r in enumerate(rows)])
    def career_high(self, pid, stat):
        stat = 'pts' if stat in ('min',) else stat
        r = self.pub.execute(f"select b.{stat} v, s.date, s.home, s.away, b.team, s.season from box b join sched s on s.id=b.game_id where b.pid=? order by v desc limit 1", (pid,)).fetchone()
        if not r: return dict(ok=True, title=self.players[pid], big='No games yet.', rows=[])
        opp = r['away'] if r['team'] == r['home'] else r['home']
        return dict(ok=True, title=f"{self.players[pid]}: career high in {LABEL[stat]}", big=f"{r['v']} vs {opp} on {r['date']}", rows=[])
    def vs_team(self, pid, team, stat):
        stat = stat or 'pts'
        r = self.pub.execute(f"select count(*) gp, avg(b.{stat}) a, max(b.{stat}) m from box b join sched s on s.id=b.game_id where b.pid=? and s.season=? and b.team != ? and (s.home=? or s.away=?)", (pid, self.season, team, team, team)).fetchone()
        if not r['gp']: return dict(ok=True, title=f'{self.players[pid]} vs {team}', big='No games against them yet.', rows=[])
        return dict(ok=True, title=f"{self.players[pid]} vs {team}: {LABEL[stat]}", big=f"{r['a']:.1f} per game", sub=f"{r['gp']} games, high of {r['m']}", rows=[])
    def triple_doubles(self, n):
        rows = self.pub.execute(f"select pid, count(*) c from box b join sched s on s.id=b.game_id where s.season=? and {REG} and ((pts>=10)+(reb>=10)+(ast>=10)+(stl>=10)+(blk>=10))>=3 group by pid order by c desc limit ?", (self.season, n)).fetchall()
        if not rows: return dict(ok=True, title='Triple-doubles', big='None yet.', rows=[])
        return dict(ok=True, title=f'Triple-doubles, {self.season}', big=f"{self.players[rows[0]['pid']]}: {rows[0]['c']}", rows=[[i + 1, self.players[r['pid']], r['c']] for i, r in enumerate(rows)])
    def team_card(self, ab, ql):
        k = re.search(r'last (\d+)', ql); k = int(k.group(1)) if k else 10
        rows = self.pub.execute(f"select s.date, s.home, s.away, s.hs, s.as_ from sched s where s.season=? and (s.home=? or s.away=?) and s.status='final' and s.counts=1 order by s.id desc", (self.season, ab, ab)).fetchall()
        if not rows: return dict(ok=True, title=ab, big='No games yet.', rows=[])
        w = sum(1 for r in rows if (r['home'] == ab) == (r['hs'] > r['as_'])); l = len(rows) - w; lk = rows[:k]; lw = sum(1 for r in lk if (r['home'] == ab) == (r['hs'] > r['as_']))
        name = self.pub.execute('select name from teams where abbr=?', (ab,)).fetchone()[0]; margin = sum((r['hs'] - r['as_']) if r['home'] == ab else (r['as_'] - r['hs']) for r in rows) / len(rows)
        return dict(ok=True, title=f'{name}: {self.season}', big=f'{w}-{l}', sub=f'Last {len(lk)}: {lw}-{len(lk) - lw} · average margin {margin:+.1f}', rows=[[r['date'], f"{r['away']} {r['as_']} at {r['home']} {r['hs']}"] for r in lk[:5]])
    def team_vs(self, a, b):
        rows = self.pub.execute("select date, home, away, hs, as_ from sched where season=? and status='final' and ((home=? and away=?) or (home=? and away=?))", (self.season, a, b, b, a)).fetchall()
        if not rows: return dict(ok=True, title=f'{a} vs {b}', big='They have not played yet this season.', rows=[])
        wa = sum(1 for r in rows if (r['home'] == a) == (r['hs'] > r['as_']))
        return dict(ok=True, title=f'{a} vs {b}, {self.season}', big=f'{a} {wa}-{len(rows) - wa}', rows=[[r['date'], f"{r['away']} {r['as_']} at {r['home']} {r['hs']}"] for r in rows])
