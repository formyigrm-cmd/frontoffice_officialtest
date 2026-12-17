"""Turns simulation events into the social feed, recaps and weekly columns. Everything written here comes from public information (box scores, records, events)."""
import json, math, random, datetime, collections
from .nlg import Writer
from .names import make_name
from pubstats import pbp

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(id INTEGER PRIMARY KEY AUTOINCREMENT, handle TEXT UNIQUE, name TEXT, kind TEXT, persona TEXT, team TEXT, bio TEXT, followers INTEGER, verified INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, account_id INTEGER, text TEXT, kind TEXT, game_id INTEGER, pid TEXT, team TEXT, series TEXT, reply_to INTEGER, likes INTEGER, reposts INTEGER, replies INTEGER, impact REAL);
CREATE INDEX IF NOT EXISTS ix_posts_ts ON posts(ts); CREATE INDEX IF NOT EXISTS ix_posts_team ON posts(team); CREATE INDEX IF NOT EXISTS ix_posts_acct ON posts(account_id); CREATE INDEX IF NOT EXISTS ix_posts_game ON posts(game_id);
CREATE TABLE IF NOT EXISTS articles(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, kind TEXT, author_id INTEGER, headline TEXT, dek TEXT, body TEXT, game_id INTEGER, team TEXT, pid TEXT);
CREATE INDEX IF NOT EXISTS ix_art_ts ON articles(ts);
CREATE TABLE IF NOT EXISTS moments(game_id INTEGER, kind TEXT, pid TEXT, team TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS game_events(game_id INTEGER PRIMARY KEY, blob BLOB);
CREATE TABLE IF NOT EXISTS clutch_season(season TEXT, phase TEXT, pid TEXT, sec REAL, pts INTEGER, fgm INTEGER, fga INTEGER, tpm INTEGER, tpa INTEGER, ftm INTEGER, fta INTEGER, reb INTEGER, ast INTEGER, stl INTEGER, blk INTEGER, tov INTEGER, PRIMARY KEY(season, phase, pid));
CREATE TABLE IF NOT EXISTS oncourt_season(season TEXT, phase TEXT, pid TEXT, team TEXT, sec REAL, pf INTEGER, pa INTEGER, PRIMARY KEY(season, phase, pid));
CREATE TABLE IF NOT EXISTS lineup_season(season TEXT, phase TEXT, team TEXT, players TEXT, sec REAL, pf INTEGER, pa INTEGER, PRIMARY KEY(season, phase, team, players));
CREATE TABLE IF NOT EXISTS shot_zones(season TEXT, phase TEXT, pid TEXT, zone TEXT, fga INTEGER, fgm INTEGER, PRIMARY KEY(season, phase, pid, zone));
"""
PRIVATE = "CREATE TABLE IF NOT EXISTS reporter_rel(account_id INTEGER PRIMARY KEY, reliability REAL);"
ANALYSTS = [('Marcus Hale', 'nerd', 'Analytics columnist. Receipts only.'), ('Dee Okafor', 'hot', 'Hot takes, daily. Not sorry.'), ('Gary Bellamy', 'old', 'Former player. Fundamentals first.'), ('Priya Nair', 'nerd', 'Film and numbers.'),
            ('Tony Ferraro', 'homer', 'Radio host. Fan first.'), ('Lena Vogel', 'narr', 'Features and storylines.'), ('Jordan Pruitt', 'contra', 'Disagrees with you.'), ('Mo Abdi', 'insider', 'League insider.')]
MULTI_CITY = ('New York', 'Los Angeles', 'Golden State', 'Oklahoma City', 'San Antonio', 'New Orleans')

def zone_of(v, dist):
    if v == 3: return 'three'
    return 'rim' if dist < 4 else 'short' if dist < 10 else 'mid'

def line_text(r, w):
    parts = [f"{r['pts']} points"]
    if r['reb'] >= 7: parts.append(f"{r['reb']} rebounds")
    if r['ast'] >= 5: parts.append(f"{r['ast']} assists")
    if r['stl'] >= 3: parts.append(f"{r['stl']} steals")
    if r['blk'] >= 3: parts.append(f"{r['blk']} blocks")
    if len(parts) == 1: parts += [f"{r['reb']} rebounds", f"{r['ast']} assists"][:2 if r['reb'] or r['ast'] else 0]
    return parts[0] if len(parts) == 1 else ', '.join(parts[:-1]) + ' and ' + parts[-1]

class FeedGen:
    def __init__(self, season, seed=0):
        self.S = season; self.pub = season.pub; self.pri = season.pri; self.label = season.label; self.w = Writer(seed + season.year * 7 + 1); self.rng = random.Random(seed * 31 + season.year)
        self.pub.executescript(SCHEMA); self.pri.executescript(PRIVATE)
        self.nick, self.city, self.abbr_full = {}, {}, {}
        for abbr, name in self.pub.execute('select abbr, name from teams'):
            city = next((c for c in MULTI_CITY if name.startswith(c)), name.split(' ')[0]); self.city[abbr] = city; self.nick[abbr] = name[len(city):].strip()
        self.names = {p.pid: p.a['name'] for t in season.teams.values() for p in t.players}
        for pid, nm in self.pub.execute('select id, name from players'): self.names.setdefault(pid, nm)
        self.rec = collections.defaultdict(lambda: [0, 0]); self.streak = collections.defaultdict(int); self.acct = {}; self.day_games = collections.defaultdict(list); self.pending = collections.defaultdict(int)
        self._accounts(); self._warm_records()
    # ---------- accounts ----------
    def _accounts(self):
        n = self.pub.execute('select count(*) from accounts').fetchone()[0]
        if n == 0:
            taken = set(self.names.values()); rng = self.rng
            def add(handle, name, kind, persona, team, bio, followers, verified=1):
                cur = self.pub.execute('INSERT OR IGNORE INTO accounts(handle,name,kind,persona,team,bio,followers,verified) VALUES(?,?,?,?,?,?,?,?)', (handle, name, kind, persona, team, bio, followers, verified)); return cur.lastrowid
            add('TheLeague', 'The League', 'league', 'bot_league', None, 'Official scores and news.', 8_400_000); add('LeagueOps', 'League Operations', 'league', 'bot_league', None, 'Fines, suspensions and rulings.', 900_000)
            add('CupHQ', 'League Cup', 'league', 'bot_league', None, 'The in-season tournament.', 1_200_000); add('Statline', 'Statline', 'bot', 'bot_stats', None, 'Answers to stat questions.', 3_100_000)
            add('PulseApp', 'Pulse', 'bot', 'bot_pulse', None, 'Highlights and alerts, fast.', 2_700_000); add('Courtside', 'Courtside', 'news', 'beat', None, 'Scores, stories and standings.', 5_600_000)
            for name, persona, bio in ANALYSTS: add(name.replace(' ', ''), name, 'analyst', persona, None, bio, rng.randint(180_000, 1_900_000))
            for i, rep in enumerate((0.95, 0.85, 0.70, 0.55)):
                nm = make_name(rng, taken); taken.add(nm); aid = add(nm.replace(' ', '').replace("'", '') + 'Wire', nm, 'insider', 'insider', None, 'National reporter. Sources.', rng.randint(300_000, 2_000_000)); self.pri.execute('INSERT OR REPLACE INTO reporter_rel VALUES(?,?)', (aid, rep))
            for abbr in self.nick:
                nm = make_name(rng, taken); taken.add(nm); add(f'{abbr}Beat_' + nm.split(' ')[-1], nm, 'beat', 'beat', abbr, f'Covers the {self.nick[abbr]}.', rng.randint(15_000, 90_000))
                for persona in ('fan_homer', 'fan_doomer', 'fan_meme', 'fan_stats'):
                    nm = make_name(rng, taken); taken.add(nm); add(f'{abbr.lower()}_{nm.split(" ")[0].lower()}{rng.randint(1, 99)}', nm.split(' ')[0] + ' ' + nm.split(' ')[1][0] + '.', 'fan', persona, abbr, f'{self.nick[abbr]} fan.', rng.randint(300, 22_000), 0)
            self.pub.commit(); self.pri.commit()
        for aid, handle, kind, persona, team in self.pub.execute('select id, handle, kind, persona, team from accounts'): self.acct[aid] = dict(handle=handle, kind=kind, persona=persona, team=team)
        self.by_kind = collections.defaultdict(list)
        for aid, a in self.acct.items(): self.by_kind[(a['kind'], a['team'])].append(aid); self.by_kind[(a['kind'], None)].append(aid)
        self.by_persona = collections.defaultdict(list)
        for aid, a in self.acct.items(): self.by_persona[a['persona']].append(aid)
    def _warm_records(self):
        for r in self.pub.execute("select home, away, hs, as_ from sched where season=? and counts=1 and status='final' order by id", (self.label,)):
            w, l = (r[0], r[1]) if r[2] > r[3] else (r[1], r[0]); self.rec[w][0] += 1; self.rec[l][1] += 1
            self.streak[w] = self.streak[w] + 1 if self.streak[w] > 0 else 1; self.streak[l] = self.streak[l] - 1 if self.streak[l] < 0 else -1
    def season_line(self, pid):
        r = self.pub.execute("select count(*) gp, sum(pts) pts, sum(fga) fga, sum(fta) fta from box b join sched s on s.id=b.game_id where b.pid=? and s.season=? and s.kind in ('reg','cup_group','cup_qf','cup_sf','playin')", (pid, self.label)).fetchone()
        gp = r['gp'] or 0; ppg = (r['pts'] or 0) / gp if gp else 0.0; ts = 100 * (r['pts'] or 0) / (2 * ((r['fga'] or 0) + 0.44 * (r['fta'] or 0))) if (r['fga'] or r['fta']) else 0.0
        return gp, ppg, ts
    def team_form(self, team, k=10):
        rows = self.pub.execute("select home, away, hs, as_ from sched where season=? and counts=1 and status='final' and (home=? or away=?) order by id desc limit ?", (self.label, team, team, k)).fetchall()
        if not rows: return 0.0, 0
        return sum((r[2] - r[3]) if r[0] == team else (r[3] - r[2]) for r in rows) / len(rows), len(rows)
    @staticmethod
    def kind_phrase(k):
        if k in ('illness', 'concussion protocol', 'back spasms', 'knee soreness', 'calf tightness', 'microfracture surgery'): return k
        return ('an ' if k[0] in 'aeiou' else 'a ') + k
    def tag(self, pid):
        gp, ppg, ts = self.season_line(pid); return 'star' if ppg >= 22 else 'starter' if ppg >= 12 else 'reserve'
    # ---------- posting ----------
    def _tip(self, date, idx): return datetime.datetime.combine(date, datetime.time(19, 0)) + datetime.timedelta(minutes=30 * min(idx // 2, 7))
    def post(self, ts, aid, text, kind, game_id=None, pid=None, team=None, series=None, reply_to=None, impact=1.0):
        f = self.pub.execute('select followers from accounts where id=?', (aid,)).fetchone()[0]; eng = max(0.0003, min(0.03, 0.0016 * impact)); likes = int(f * eng * self.rng.lognormvariate(0, 0.7)); rep = int(likes * self.rng.uniform(0.08, 0.3)); rpl = int(likes * self.rng.uniform(0.02, 0.1))
        cur = self.pub.execute('INSERT INTO posts(ts,account_id,text,kind,game_id,pid,team,series,reply_to,likes,reposts,replies,impact) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (ts.isoformat(timespec='minutes'), aid, text, kind, game_id, pid, team, series, reply_to, likes, rep, rpl, impact)); return cur.lastrowid
    def _pick(self, kind, team=None, persona=None):
        pool = self.by_persona[persona] if persona else self.by_kind[(kind, team)]; return self.rng.choice(pool) if pool else self.by_kind[('league', None)][0]
    # ---------- per game ----------
    def on_game(self, g, box, ev):
        names = self.names; day = datetime.date.fromisoformat(g['date']); h, a = g['home'], g['away']; hs, as_ = g['hs'], g['as_']; won_home = hs > as_; w, l = (h, a) if won_home else (a, h); ws, ls = max(hs, as_), min(hs, as_)
        for t, won in ((w, True), (l, False)):
            self.rec[t][0 if won else 1] += 1 if g['counts'] else 0
            if g['counts']: self.streak[t] = (self.streak[t] + 1 if self.streak[t] > 0 else 1) if won else (self.streak[t] - 1 if self.streak[t] < 0 else -1)
        rows = {r['pid']: dict(r, team=(a if i == 0 else h)) for i, tm in enumerate(box['teams']) for r in tm}
        star_w = max((r for r in rows.values() if r['team'] == w), key=lambda r: r['pts'] + 0.7 * r['reb'] + 0.9 * r['ast'] + 1.5 * (r['stl'] + r['blk'])); star_any = max(rows.values(), key=lambda r: r['pts'] + 0.7 * r['reb'] + 0.9 * r['ast'])
        moments = pbp.moments(ev, names, (a, h)); sig = 4.0 if g['kind'] in ('playoff',) else 3.0 if g['kind'] == 'cup_final' else 1.5 if g['kind'] in ('cup_qf', 'cup_sf', 'playin') else 1.0
        kinds = {m['kind']: m for m in moments}; flow = kinds.get('flow', {})
        if 'buzzer_beater' in kinds: sig += 5
        elif 'game_winner' in kinds: sig += 3
        if 'comeback' in kinds: sig += 2 + kinds['comeback']['deficit'] / 10
        if box['ot']: sig += 1.2 * box['ot']
        pw = self.rec[w][0] / max(1, sum(self.rec[w])); pl = self.rec[l][0] / max(1, sum(self.rec[l])); upset = g['counts'] and sum(self.rec[w]) >= 12 and pw + 0.22 < pl; sig += 1.5 if upset else 0
        big = max(rows.values(), key=lambda r: r['pts']); dd = lambda r: sum(1 for k in ('pts', 'reb', 'ast', 'stl', 'blk') if r[k] >= 10); tds = [r for r in rows.values() if dd(r) >= 3]
        if big['pts'] >= 50: sig += 4
        elif big['pts'] >= 40: sig += 2
        if tds: sig += 1
        self.day_games[day].append(dict(id=g['id'], w=w, l=l, ws=ws, ls=ls, sig=sig, star=star_w, rows=rows, moments=kinds, hm=h, kind=g['kind'], ot=box['ot'], ev=ev, series=g['series'], note=g['note'], neutral=g['neutral'], idx=len(self.day_games[day])))
        idx = self.day_games[day][-1]['idx']; end = self._tip(day, idx) + datetime.timedelta(hours=2, minutes=35 + 12 * box['ot']); gid = g['id']
        base = dict(w=self.nick[w], l=self.nick[l], ws=ws, ls=ls, star=names[star_w['pid']], line=line_text(star_w, self.w), pts=star_w['pts'], fg=f"{star_w['fgm']}-of-{star_w['fga']}", opp=self.nick[l], team=self.nick[w], p=names[star_w['pid']], margin=ws - ls, ot='OT' if box['ot'] == 1 else f"{box['ot']}OT", pull='a big run late', coach_line='', extra=(f" and added {star_w['ast']} assists" if star_w['ast'] >= 6 else f" with {star_w['reb']} boards" if star_w['reb'] >= 9 else ''), when_note='', coach_line_fan='')
        mood_w = 'pos'
        self.post(end, self._pick('league'), self.w.say('final_bot_ot' if box['ot'] else 'final_bot', base, 'bot_league'), 'final', gid, star_w['pid'], w, g['series'], impact=0.6 + 0.1 * sig)
        if g['counts'] or g['kind'] == 'playoff':
            for t, won in ((w, True), (l, False)):
                b = dict(base, team=self.nick[t], coach_line='')
                self.post(end + datetime.timedelta(minutes=self.rng.randint(5, 40)), self._pick('beat', t), self.w.say(('beat_close' if ws - ls <= 5 else 'beat_recap_easy' if ws - ls >= 15 else 'beat_recap') if won else 'beat_loss', b, 'beat'), 'recap', gid, star_w['pid'], t, g['series'], impact=0.8 + 0.05 * sig)
        for r in rows.values():
            if r['pts'] >= 50: self.post(end + datetime.timedelta(minutes=6), self._pick('bot', None, 'bot_stats'), self.w.say('milestone_50', dict(base, p=names[r['pid']], pts=r['pts'], opp=self.nick[l if r['team'] == w else w], fg=f"{r['fgm']}-of-{r['fga']}"), 'bot_stats'), 'milestone', gid, r['pid'], r['team'], impact=3.0)
            elif r['pts'] >= 40 or (r['pts'] >= 35 and self.rng.random() < 0.3): self.post(end + datetime.timedelta(minutes=8), self._pick('bot', None, 'bot_stats'), self.w.say('milestone_pts', dict(base, p=names[r['pid']], pts=r['pts'], reb=r['reb'], ast=r['ast'], fg=f"{r['fgm']}-of-{r['fga']}", line=line_text(r, self.w), opp=self.nick[l if r['team'] == w else w], pts_ct=self.rng.randint(2, 18), when_note=''), 'bot_stats'), 'milestone', gid, r['pid'], r['team'], impact=1.6)
            if dd(r) >= 3 and r in tds: self.post(end + datetime.timedelta(minutes=9), self._pick('bot', None, 'bot_pulse'), self.w.say('milestone_td', dict(base, p=names[r['pid']], line=line_text(r, self.w), pts=r['pts'], reb=r['reb'], ast=r['ast'], td_ct=self.rng.randint(1, 20)), 'bot_pulse'), 'milestone', gid, r['pid'], r['team'], impact=1.4)
            if r['tpm'] >= 9: self.post(end + datetime.timedelta(minutes=10), self._pick('bot', None, 'bot_pulse'), self.w.say('milestone_threes', dict(base, p=names[r['pid']], tpm=r['tpm'], tpa=r['tpa'], opp=self.nick[l if r['team'] == w else w]), 'bot_pulse'), 'milestone', gid, r['pid'], r['team'], impact=1.3)
        m = kinds.get('buzzer_beater') or kinds.get('game_winner')
        if m:
            wp = names[m['pid']]; cx = dict(base, p=wp, secs=max(1, m['seconds_left']), shot='jumper'); key = 'buzzer' if m['kind'] == 'buzzer_beater' else 'game_winner'; n = self.rng.randint(8, 15) if m['kind'] == 'buzzer_beater' else self.rng.randint(4, 8)
            self.post(end - datetime.timedelta(minutes=2), self._pick('bot', None, 'bot_pulse'), self.w.say(key, cx, 'bot_pulse', 'pos'), 'moment', gid, m['pid'], w, g['series'], impact=6.0)
            for i in range(n):
                persona = self.rng.choice(['hot', 'homer', 'narr', 'fan_meme', 'fan_homer', 'fan_doomer', 'nerd']); aid = self._pick('fan', w if persona.startswith('fan') else None, persona) if not persona.startswith('fan') else self._pick('fan', self.rng.choice([w, l]))
                neg = self.acct[aid]['team'] == l; self.post(end + datetime.timedelta(minutes=self.rng.randint(0, 25)), aid, self.w.say(key + '_neg' if neg else key, dict(cx, sad=''), self.acct[aid]['persona'], 'neg' if neg else 'pos'), 'moment', gid, m['pid'], w, g['series'], impact=3.5)
        if 'comeback' in kinds: self.post(end + datetime.timedelta(minutes=4), self._pick('bot', None, 'bot_pulse'), self.w.say('comeback', dict(base, deficit=kinds['comeback']['deficit']), 'bot_pulse', 'pos'), 'moment', gid, star_w['pid'], w, impact=3.0)
        elif ws - ls >= 28: self.post(end + datetime.timedelta(minutes=5), self._pick('bot', None, 'bot_pulse'), self.w.say('blowout', base, 'bot_pulse'), 'moment', gid, None, w, impact=1.0)
        if upset: self.post(end + datetime.timedelta(minutes=7), self._pick('league'), self.w.say('upset', dict(base, rec_w=f'{self.rec[w][0]}-{self.rec[w][1]}', rec_l=f'{self.rec[l][0]}-{self.rec[l][1]}', l_streak=max(3, self.streak[l])), 'bot_league'), 'moment', gid, None, w, impact=2.0)
        for t in (w, l):
            n = abs(self.streak[t])
            if g['counts'] and n >= 5 and n % 1 == 0 and (n in (5, 8, 10, 12, 15) or n % 5 == 0): self.post(end + datetime.timedelta(minutes=12), self._pick('beat', t), self.w.say('streak_w' if self.streak[t] > 0 else 'streak_l', dict(base, team=self.nick[t], n=n, opp=self.nick[l if t == w else w]), 'beat', 'pos' if self.streak[t] > 0 else 'neg'), 'streak', gid, None, t, impact=1.5)
        nfans = 1 + int(sig // 2.5) if self.rng.random() < min(1.0, 0.18 + 0.15 * sig) else 0
        for i in range(nfans):
            t = self.rng.choice([w, l]); aid = self._pick('fan', t); won = t == w; persona = self.acct[aid]['persona']
            self.post(end + datetime.timedelta(minutes=self.rng.randint(1, 50)), aid, self.w.say('fan_win' if won else 'fan_loss', dict(base, team=self.nick[t], opp=self.nick[l if won else w]), persona, 'pos' if won else 'neg'), 'fan', gid, star_w['pid'] if won else None, t, impact=0.5 + 0.1 * sig)
        if g['kind'] == 'playoff' and g['series']:
            s = self.pub.execute('select * from series where season=? and id=?', (self.label, g['series'])).fetchone()
            if s and s['winner']:
                win, lose = s['winner'], (s['lo'] if s['winner'] == s['hi'] else s['hi']); nxt = ['', 'second round', 'conference finals', 'NBA Finals', 'championship'][s['round']]
                cx = dict(base, w=self.nick[win], l=self.nick[lose], sw=max(s['hi_w'], s['lo_w']), sl=min(s['hi_w'], s['lo_w']), nxt=nxt, star=names[star_w['pid']])
                self.post(end + datetime.timedelta(minutes=3), self._pick('league'), self.w.say('champion' if s['round'] == 4 else 'series_clinch', cx, 'bot_league', 'pos'), 'series', gid, star_w['pid'], win, s['id'], impact=9.0 if s['round'] == 4 else 4.0)
                for i in range(self.rng.randint(5, 12) if s['round'] == 4 else self.rng.randint(2, 5)): persona = self.rng.choice(['hot', 'narr', 'old', 'nerd', 'homer', 'contra']); aid = self._pick('analyst', None, persona); self.post(end + datetime.timedelta(minutes=self.rng.randint(4, 40)), aid, self.w.say('champion' if s['round'] == 4 else 'series_clinch', cx, persona, 'pos'), 'series', gid, star_w['pid'], win, s['id'], impact=4.0)
            elif s:
                a_, b_ = (s['hi_w'], s['lo_w']) if s['hi_w'] >= s['lo_w'] else (s['lo_w'], s['hi_w']); leader = s['hi'] if s['hi_w'] >= s['lo_w'] else s['lo']
                if s['hi_w'] != s['lo_w']: self.post(end + datetime.timedelta(minutes=2), self._pick('beat', w), self.w.say('series_lead', dict(base, leader=self.nick[leader], a=a_, b=b_, g=g['game_no']), 'beat'), 'series', gid, None, w, s['id'], impact=1.5)
        if g['kind'] == 'cup_final':
            self.post(end + datetime.timedelta(minutes=3), self._pick('league'), self.w.say('cup_final', base, 'bot_league', 'pos'), 'cup', gid, star_w['pid'], w, impact=5.0)
    # ---------- injuries from the events table ----------
    def on_injuries(self, day):
        for ev in self.pub.execute("select * from events where season=? and date=? and kind='injury' and id>?", (self.label, day.isoformat(), self.pending['inj_id'])).fetchall():
            self.pending['inj_id'] = max(self.pending['inj_id'], ev['id']); inj = self.pub.execute('select kind, est from injuries where pid=? and season=? and start=? order by rowid desc limit 1', (ev['pid'], self.label, day.isoformat())).fetchone()
            if not inj: continue
            nm = self.names[ev['pid']]; t = ev['team']; cx = dict(p=nm, kind=self.kind_phrase(inj['kind']), est=inj['est'], team=self.nick[t], sad='', tag=self.tag(ev['pid'])); ts = datetime.datetime.combine(day, datetime.time(22, 30)) + datetime.timedelta(minutes=self.rng.randint(0, 60))
            star = self.pub.execute("select max(pts) from season_stats where player_id=?", (ev['pid'],)).fetchone()[0] or 0; imp = 1.0 + (2.0 if star >= 20 else 0.0) + (1.5 if inj['est'] in ('out for the season', '3+ months') else 0.0)
            self.post(ts, self._pick('beat', t), self.w.say('injury_beat', cx, 'beat'), 'injury', None, ev['pid'], t, impact=imp)
            if inj['est'] != 'day-to-day' or imp >= 3:
                rep = self._pick('insider', None, 'insider'); self.post(ts + datetime.timedelta(minutes=8), rep, self.w.say('injury_insider', cx, 'insider'), 'injury', None, ev['pid'], t, impact=imp * 1.4)
                for i in range(self.rng.randint(1, 3) if imp >= 3 else 1): self.post(ts + datetime.timedelta(minutes=self.rng.randint(10, 60)), self._pick('fan', t), self.w.say('injury_fan', cx, 'fan_meme' if i % 2 else 'fan_doomer', 'neg'), 'injury', None, ev['pid'], t, impact=imp * 0.6)
    # ---------- end of day ----------
    def on_day_end(self, day):
        self.on_injuries(day); games = sorted(self.day_games.get(day, []), key=lambda x: -x['sig'])
        for gm in games[:max(2, len(games) // 3)] + [x for x in games[3:] if x['kind'] in ('playoff', 'cup_final')]:
            self._recap_article(day, gm)
        if games:
            top = games[0]; names = self.names
            for persona in self.rng.sample(['nerd', 'hot', 'old', 'narr', 'contra', 'homer'], 3):
                aid = self._pick('analyst', None, persona); t = top['w']; key = {'nerd': 'take_nerd', 'hot': 'take_pos', 'old': 'take_pos', 'narr': 'shootaround', 'contra': 'take_neg', 'homer': 'take_pos'}[persona]
                neg_ = key == 'take_neg' or persona == 'contra'
                if neg_ or (persona == 'nerd' and self.team_form(t)[0] < 0): t = top['l']; neg_ = True            # negative takes are about the team that lost
                star_pid = top['star']['pid'] if not neg_ else max((r for r in top['rows'].values() if r['team'] == t), key=lambda r: r['pts'] + r['reb'] + r['ast'])['pid']
                gp, ppg, ts = self.season_line(star_pid); net, k = self.team_form(t)
                if persona == 'nerd': key = 'take_nerd_neg' if neg_ or net < 0 else 'take_nerd'
                elif neg_: key = 'take_neg'
                note = f"The {self.nick[top['l']]} lost {top['ls']}-{top['ws']} to the {self.nick[top['w']]}." if neg_ else f"The {self.nick[top['w']]} beat the {self.nick[top['l']]} {top['ws']}-{top['ls']}."
                cx = dict(team=self.nick[t], p=names[star_pid], when_note=note, team_net=f'{net:+.1f}', team_net_abs=f'{abs(net):.1f}', k=k, ppg=f'{ppg:.1f}', ts=f'{ts:.1f}', line=line_text(top['star'], self.w), line_short=line_text(top['star'], self.w).split(',')[0], pull='a run')
                self.post(datetime.datetime.combine(day, datetime.time(23, 40)) + datetime.timedelta(minutes=self.rng.randint(0, 50)), aid, self.w.say(key, cx, persona, 'neg' if neg_ else 'pos'), 'take', top['id'], star_pid, t, impact=2.0)
        if day.weekday() == 0 and self.S.phase != 'playoffs': self.weekly(day)
        self.pub.commit(); self.day_games.pop(day, None)
    def _recap_article(self, day, gm):
        names, w, l = self.names, gm['w'], gm['l']; star = gm['star']; ev = gm['ev']
        qend = {}; last = (0, 0)
        for q, t, kind, ti, pid, pl in ev:
            if kind == 'score': last = pl
            qend[q] = last
        qs = []; prev = (0, 0)
        for q in sorted(qend): qs.append((qend[q][0] - prev[0], qend[q][1] - prev[1])); prev = qend[q]
        head = self.w.expand(self.w.rng.choice(['<carried> the {w} past the {l}', '{star_last}, {w} <win_verb> {l}, {ws}-{ls}', '{w} {ws}, {l} {ls}: {star_last} <scored> {pts}', '{star_last} <carried> {w} in a {ws}-{ls} win over {l}']), dict(w=self.nick[w], l=self.nick[l], ws=gm['ws'], ls=gm['ls'], star_last=names[star['pid']].split(' ')[-1], pts=star['pts']))
        head = head[0].upper() + head[1:]; mom = gm['moments']; flow = mom.get('flow', {}); a = self._pick('news', None, 'beat')
        extras = [f"{star['reb']} rebounds" if star['reb'] >= 7 else '', f"{star['ast']} assists" if star['ast'] >= 5 else '', f"{star['stl']} steals" if star['stl'] >= 3 else '', f"{star['blk']} blocks" if star['blk'] >= 3 else '']; extras = [x for x in extras if x]
        ex = (' and ' + ' and '.join(extras[:2])) if extras else ''
        p1 = f"{self.city[w]} — {names[star['pid']]} {self.w.expand('<scored>', {})} {star['pts']} points on {star['fgm']}-of-{star['fga']} shooting{(', adding ' + ' and '.join(extras[:2])) if extras else ''}, and the {self.nick[w]} {self.w.expand('<blowout_verb>' if gm['ws'] - gm['ls'] >= 15 else '<close_verb>' if gm['ws'] - gm['ls'] <= 5 else '<win_verb>', {})} the {self.nick[l]} {gm['ws']}-{gm['ls']}"
        p1 += ' in ' + ('overtime' if gm['ot'] == 1 else f"{gm['ot']} overtimes") + '.' if gm['ot'] else '.'
        bits = []
        if 'big_run' in mom: bits.append(f"The biggest swing was a {mom['big_run']['run']}-0 run by the {self.nick[gm['hm'] if mom['big_run']['team'] == 1 else (gm['w'] if gm['l'] == gm['hm'] else gm['l'])]}.")
        if flow: bits.append(f"There were {flow['lead_changes']} lead changes and {flow['ties']} ties, with the largest lead at {max(flow['largest_lead'])}.")
        if 'comeback' in mom: bits.append(f"The {self.nick[w]} erased a {mom['comeback']['deficit']}-point deficit.")
        if 'game_winner' in mom or 'buzzer_beater' in mom: m_ = mom.get('buzzer_beater') or mom['game_winner']; bits.append(f"{names[m_['pid']]} delivered the winner with {m_['seconds_left']} seconds left.")
        others = sorted([r for r in gm['rows'].values() if r['pid'] != star['pid']], key=lambda r: -r['pts'])[:2]
        bits.append(' '.join(f"{names[r['pid']]} added {r['pts']} for the {self.nick[(w if r['team'] == w else l)]}." for r in others))
        if qs:
            wi = 1 if gm['w'] == gm['hm'] else 0; best = max(range(len(qs)), key=lambda i: qs[i][wi] - qs[i][1 - wi]); d = qs[best][wi] - qs[best][1 - wi]
            if d >= 6: bits.insert(0, f"The {self.nick[w]} won the {['first', 'second', 'third', 'fourth', 'overtime'][min(best, 4)]} {'period' if best > 3 else 'quarter'} {qs[best][wi]}-{qs[best][1 - wi]} to take control.")
        p2 = ' '.join(bits); rw, rl = self.rec[w], self.rec[l]
        if gm['kind'] == 'playoff':
            sr = self.pub.execute('select * from series where season=? and id=?', (self.label, gm['series'])).fetchone(); rd = ['', 'first round', 'conference semifinals', 'conference finals', 'NBA Finals'][sr['round']]
            ws_, ls_ = (sr['hi_w'], sr['lo_w']) if sr['hi'] == w else (sr['lo_w'], sr['hi_w'])
            p3 = f"The {self.nick[w]} won the {rd} series {ws_}-{ls_}." if sr['winner'] == w else f"The {self.nick[w]} lead the {rd} series {ws_}-{ls_}." if ws_ > ls_ else f"The {rd} series is tied {ws_}-{ls_}." if ws_ == ls_ else f"The {self.nick[l]} lead the {rd} series {ls_}-{ws_}."
        else: p3 = f"The {self.nick[w]} improved to {rw[0]}-{rw[1]}; the {self.nick[l]} fell to {rl[0]}-{rl[1]}."
        self.pub.execute('INSERT INTO articles(ts,kind,author_id,headline,dek,body,game_id,team,pid) VALUES(?,?,?,?,?,?,?,?,?)', (datetime.datetime.combine(day, datetime.time(23, 59)).isoformat(timespec='minutes'), 'recap', a, head, f"{self.nick[w]} {gm['ws']}, {self.nick[l]} {gm['ls']}", '\n\n'.join([p1, p2, p3]), gm['id'], w, star['pid']))
    def weekly(self, day):
        rows = self.pub.execute("select t.abbr, t.name from teams t").fetchall(); w = self.rec
        board = sorted(rows, key=lambda r: -(w[r[0]][0] / max(1, sum(w[r[0]]))))[:10]
        body = '\n'.join(f"{i}. {self.nick[a]} ({w[a][0]}-{w[a][1]})" for i, (a, n) in enumerate(board, 1)); self.pub.execute('INSERT INTO articles(ts,kind,author_id,headline,dek,body,game_id,team,pid) VALUES(?,?,?,?,?,?,?,?,?)', (datetime.datetime.combine(day, datetime.time(9, 0)).isoformat(timespec='minutes'), 'power_rankings', self._pick('analyst', None, 'nerd'), f'Power rankings: week of {day:%b %d}', 'Where all 30 teams stand.', body, None, None, None))
