import os, re, json, zlib, shutil, random, sqlite3, datetime, statistics as st, collections, unittest, time
SRC = os.environ.get('GMGAME_SAVE', 'saves/dev'); DEMO = '/tmp/t_apps'
LEAK = [r'\bovr\b', r'\boverall\b', r'\brating', r'\bbaseline\b', r'\bpotential\b', r'private\.db', r'\b(?:PG|SG|SF|PF|C) \d{2}\b']
BAD_TEXT = r'[{}<>]|\bNone\b|\bnan\b|\bnull\b'

def build():
    from engine.season import Season
    shutil.rmtree(DEMO, ignore_errors=True); shutil.copytree(SRC, DEMO); t0 = time.time(); S = Season(DEMO, 2027, seed=21, feed=True); S.run(); S.pub.commit(); return S, time.time() - t0

class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not hasattr(Fixture, 'S'): Fixture.S, Fixture.secs = build()
        cls.S = Fixture.S; cls.db = sqlite3.connect(DEMO + '/public.db'); cls.db.row_factory = sqlite3.Row; cls.names = dict(cls.db.execute('select id, name from players'))

class EventStream(Fixture):
    def test_events_reproduce_every_box_score(self):
        from pubstats import pbp
        gids = [r[0] for r in self.db.execute('select game_id from game_events order by random() limit 120')]; self.assertGreaterEqual(len(gids), 100)
        for gid in gids:
            ev = json.loads(zlib.decompress(self.db.execute('select blob from game_events where game_id=?', (gid,)).fetchone()[0])); box = {r['pid']: r for r in self.db.execute('select * from box where game_id=?', (gid,))}
            pts = collections.Counter(); fga = collections.Counter(); ast = collections.Counter(); reb = collections.Counter(); stl = collections.Counter(); tov = collections.Counter()
            for q, t, k, ti, pid, pl in ev:
                if k == 'fg':
                    fga[pid] += 1
                    if pl[1]: pts[pid] += pl[0]
                    if pl[3]: ast[pl[3]] += 1
                    if pl[5]: reb[pl[5]] += 1
                elif k == 'ft': pts[pid] += pl[1]
                elif k == 'reb': reb[pid] += 1
                elif k == 'tov': tov[pid] += 1; stl[pl] += 1 if pl else 0
            for pid, r in box.items(): self.assertEqual((pts[pid], fga[pid] - 0, ast[pid]), (r['pts'], r['fga'], r['ast']), (gid, pid))
            g = self.db.execute('select hs, as_ from sched where id=?', (gid,)).fetchone(); self.assertEqual(tuple(ev[-1][5]), (g['as_'], g['hs'])); self.assertEqual(ev[-1][2], 'final')
            rep = pbp.replay(ev)
            for pid, r in box.items(): self.assertAlmostEqual(rep['secs'][pid] / 60, r['min'], delta=1.2); self.assertEqual(rep['pm'][pid], r['pm'])
    def test_moments_are_consistent_with_the_final_score(self):
        for m in self.db.execute("select m.*, s.hs, s.as_, s.home, s.away from moments m join sched s on s.id=m.game_id where m.kind in ('game_winner','buzzer_beater')").fetchall():
            d = json.loads(m['data']); winner = m['home'] if m['hs'] > m['as_'] else m['away']; self.assertEqual(m['team'], winner); self.assertLessEqual(d['seconds_left'], 30); self.assertLessEqual(d['margin'], 3 + d['pts'])
    def test_playing_with_recording_does_not_change_results(self):
        from engine.season import Season
        shutil.rmtree('/tmp/t_apps_plain', ignore_errors=True); shutil.copytree(SRC, '/tmp/t_apps_plain'); P = Season('/tmp/t_apps_plain', 2027, seed=21); P.run(until=datetime.date(2027, 12, 20))
        q = "select id,hs,as_ from sched where status='final' and date<='2027-12-20' order by id"; a = [tuple(r) for r in P.pub.execute(q)]; b = [tuple(r) for r in self.db.execute(q)]
        self.assertGreater(len(a), 300); self.assertEqual(a, b)

class Advanced(Fixture):
    @classmethod
    def setUpClass(cls):
        super().setUpClass(); from pubstats import advstats
        cls.rows, cls.lg = advstats.compute(cls.db, '2027-28'); cls.advstats = advstats
    def test_basic_formulas_are_exact(self):
        for pid in random.Random(1).sample([r['pid'] for r in self.rows.values() if r['gp'] > 30], 8):
            r = next(x for x in self.rows.values() if x['pid'] == pid); c = self.db.execute("select sum(pts) pts, sum(fga) fga, sum(fta) fta, sum(fgm) fgm, sum(tpm) tpm from box b join sched s on s.id=b.game_id where b.pid=? and s.season='2027-28' and s.kind in ('reg','cup_group','cup_qf','cup_sf','playin')", (pid,)).fetchone()
            self.assertAlmostEqual(r['ts'], 100 * c['pts'] / (2 * (c['fga'] + 0.44 * c['fta'])), places=6); self.assertAlmostEqual(r['efg'], 100 * (c['fgm'] + 0.5 * c['tpm']) / c['fga'], places=6)
    def test_league_level_sanity(self):
        tot = sum(r['min'] for r in self.rows.values()); self.assertAlmostEqual(sum(r['per'] * r['min'] for r in self.rows.values()) / tot, 15.0, delta=0.05)
        big = [r for r in self.rows.values() if r['min'] >= 1000]; self.assertTrue(19 < st.mean(r['usg'] for r in big) < 23); self.assertTrue(2.2 < st.pstdev(r['bpm'] for r in big) < 4.0)
        for t, w in self.lg['wins'].items(): self.assertAlmostEqual(sum(r['ws'] for r in self.rows.values() if r['team'] == t), w, places=6)
        for t in ('ATL', 'NYK'):
            self.assertTrue(19 < sum(r['usg'] * r['min'] for r in self.rows.values() if r['team'] == t) / sum(r['min'] for r in self.rows.values() if r['team'] == t) < 21.5)
        import numpy as np; self.assertGreater(np.corrcoef([r['per'] for r in big], [r['ws48'] for r in big])[0, 1], 0.8); self.assertGreater(np.corrcoef([r['per'] for r in big], [r['bpm'] for r in big])[0, 1], 0.75)
    def test_on_off_and_lineups_tie_back_to_team_totals(self):
        for t in ('ATL', 'DAL', 'MEM'):
            on = self.db.execute("select sum(pf) pf, sum(pa) pa, sum(sec) sec from oncourt_season where season='2027-28' and phase='reg' and team=?", (t,)).fetchone(); self.assertGreater(on['sec'], 0)
            pts = self.db.execute("select sum(case when home=? then hs else as_ end) f from sched where season='2027-28' and status='final' and kind in ('reg','cup_group','cup_qf','cup_sf','playin') and (home=? or away=?)", (t, t, t)).fetchone()['f']
            self.assertAlmostEqual(on['pf'] / 5, pts, delta=pts * 0.002)                          # five players are on the floor at once
        z = self.db.execute("select sum(fga) a from shot_zones where phase='reg'").fetchone()['a']; box = self.db.execute("select sum(b.fga) a from box b join sched s on s.id=b.game_id where s.kind in ('reg','cup_group','cup_qf','cup_sf','playin')").fetchone()['a']; self.assertEqual(z, box)

class Feed(Fixture):
    def test_volume_variety_and_cleanliness(self):
        n = self.db.execute('select count(*) from posts').fetchone()[0]; d = self.db.execute('select count(distinct text) from posts').fetchone()[0]
        self.assertGreater(n, 6000); self.assertGreater(d / n, 0.90); self.assertGreater(self.db.execute('select count(*) from articles').fetchone()[0], 300); self.assertLess(self.secs, 90)
        for (t,) in self.db.execute('select text from posts'): self.assertIsNone(re.search(BAD_TEXT, t), t); self.assertTrue(8 < len(t) < 400, t)
        for h, b in self.db.execute('select headline, body from articles'): self.assertIsNone(re.search(BAD_TEXT, h + b), h)
        kinds = {r[0] for r in self.db.execute('select distinct kind from posts')}; self.assertTrue({'final', 'recap', 'fan', 'moment', 'injury', 'take', 'milestone', 'streak', 'series'} <= kinds, kinds)
    def test_no_hidden_information_in_any_text(self):
        for (t,) in self.db.execute('select text from posts union all select body from articles union all select headline from articles'):
            for pat in LEAK: self.assertIsNone(re.search(pat, t, re.I if 'PG' not in pat else 0), (pat, t))
    def test_numbers_in_posts_are_true(self):
        for r in self.db.execute("select p.text, s.hs, s.as_ from posts p join sched s on s.id=p.game_id where p.kind='final' order by random() limit 300"):
            self.assertTrue(str(r['hs']) in r['text'] and str(r['as_']) in r['text'], r['text'])
        for r in self.db.execute("select p.text, p.pid, b.pts from posts p join accounts a on a.id=p.account_id join box b on b.game_id=p.game_id and b.pid=p.pid where p.kind='milestone' and a.persona='bot_stats'"):
            self.assertGreaterEqual(r['pts'], 30)
        for r in self.db.execute("select a.body, s.hs, s.as_ from articles a join sched s on s.id=a.game_id where a.kind='recap' order by random() limit 100"):
            self.assertTrue(f"{max(r['hs'], r['as_'])}-{min(r['hs'], r['as_'])}" in r['body'], r['body'][:120])
    def test_every_game_has_one_final_post_and_big_moments_get_noticed(self):
        n = self.db.execute("select count(*) from sched where status='final'").fetchone()[0]; self.assertEqual(self.db.execute("select count(distinct game_id) from posts where kind='final'").fetchone()[0], n)
        self.assertEqual(self.db.execute("select count(*) c from (select game_id from posts where kind='final' group by game_id having count(*)>1)").fetchone()[0], 0)
        for m in self.db.execute("select game_id from moments where kind='buzzer_beater'").fetchall(): self.assertGreaterEqual(self.db.execute("select count(*) from posts where game_id=? and kind='moment'", (m[0],)).fetchone()[0], 8)
    def test_reporters_have_hidden_reliability_that_is_not_public(self):
        pri = sqlite3.connect(DEMO + '/private.db'); rel = sorted(r[0] for r in pri.execute('select reliability from reporter_rel')); self.assertEqual(rel, [0.55, 0.70, 0.85, 0.95])
        self.assertNotIn('reliability', {r[1] for r in self.db.execute('pragma table_info(accounts)')}); self.assertEqual(self.db.execute("select count(*) from accounts where kind='insider'").fetchone()[0], 4)
        self.assertEqual(self.db.execute('select count(*) from accounts').fetchone()[0], 6 + 8 + 4 + 30 + 120)
    def test_post_times_follow_the_games(self):
        for r in self.db.execute("select p.ts, s.date from posts p join sched s on s.id=p.game_id where p.kind in ('final','recap') order by random() limit 300"):
            t = datetime.datetime.fromisoformat(r['ts']); d = datetime.date.fromisoformat(r['date']); self.assertTrue(datetime.datetime.combine(d, datetime.time(21, 0)) <= t <= datetime.datetime.combine(d + datetime.timedelta(days=1), datetime.time(3, 0)), (r['ts'], r['date']))

class Statline(Fixture):
    def setUp(self): from pubstats.statline import Statline as S; self.S = S(self.db, '2027-28')
    def test_answers_match_direct_queries(self):
        a = self.S.answer('Who leads the league in points?'); rows = self.db.execute("select pid, 1.0*sum(pts)/count(*) v from box b join sched s on s.id=b.game_id where s.season='2027-28' and s.kind in ('reg','cup_group','cup_qf','cup_sf','playin') group by pid having count(*)>=41 and sum(min)/count(*)>=15 order by v desc limit 1").fetchone()
        self.assertTrue(self.names[rows['pid']] in a['big']); self.assertTrue(f"{rows['v']:.1f}" in a['big'])
        a = self.S.answer('Knicks record'); rows = self.db.execute("select home, hs, as_ from sched where season='2027-28' and counts=1 and status='final' and (home='NYK' or away='NYK')").fetchall(); w = sum(1 for r in rows if (r['home'] == 'NYK') == (r['hs'] > r['as_'])); self.assertEqual(a['big'], f'{w}-{len(rows) - w}')
        a = self.S.answer('most points in a game this season'); mx = self.db.execute("select max(b.pts) from box b join sched s on s.id=b.game_id where s.season='2027-28' and s.kind in ('reg','cup_group','cup_qf','cup_sf','playin')").fetchone()[0]; self.assertTrue(f': {mx} vs' in a['big'])
        a = self.S.answer('most triple-doubles'); self.assertTrue(a['ok'] and a['rows'])
        star = self.db.execute("select pid from box group by pid order by sum(pts) desc limit 1").fetchone()[0]; a = self.S.answer(f'{self.names[star]} career high in points'); hi = self.db.execute('select max(pts) from box where pid=?', (star,)).fetchone()[0]; self.assertTrue(a['big'].startswith(str(hi)))
        a = self.S.answer(f'{self.names[star]} averages'); self.assertEqual(a['title'].split(':')[0], self.names[star])
    def test_unknown_question_is_handled(self):
        a = self.S.answer('what is the weather'); self.assertFalse(a['ok'])

class Pages(Fixture):
    @classmethod
    def setUpClass(cls):
        super().setUpClass(); os.environ['GMGAME_SAVE'] = DEMO
        from app import create_app; cls.c = create_app().test_client()
    def test_every_page_renders_without_leaks(self):
        gids = [r[0] for r in self.db.execute('select id from sched where status="final" order by random() limit 25')]; pids = [r[0] for r in self.db.execute('select pid from box group by pid order by random() limit 25')]
        dates = [r[0] for r in self.db.execute('select distinct date from sched order by random() limit 8')]; accts = [r[0] for r in self.db.execute('select handle from accounts order by random() limit 10')]; aids = [r[0] for r in self.db.execute('select id from articles order by random() limit 8')]
        urls = ['/social', '/social?k=analysts', '/social?k=insiders', '/social?k=fans&t=ATL', '/social?p=2', '/courtside', '/ref', '/ref/leaders', '/ask', '/ask?q=most+rebounds+in+a+game', '/pulse', '/standings'] + [f'/courtside/game/{g}' for g in gids] + [f'/courtside/game/{gids[0]}?all=1'] + [f'/ref/box/{g}' for g in gids[:8]] + [f'/ref/pbp/{g}' for g in gids[:8]] + [f'/watch/{gids[0]}'] + [f'/ref/player/{p}' for p in pids] + [f'/courtside?d={d}' for d in dates] + [f'/social/@{h}' for h in accts] + [f'/courtside/article/{a}' for a in aids]
        for u in urls:
            r = self.c.get(u); self.assertEqual(r.status_code, 200, u); html = r.get_data(as_text=True)
            for pat in LEAK: self.assertIsNone(re.search(pat, html, 0 if 'PG' in pat else re.I), (u, pat))
            self.assertIsNone(re.search(r'\{\{|\bNone\b', html), u)
    def test_reference_play_by_play_is_delayed_but_courtside_is_immediate(self):
        from engine.season import Season
        shutil.rmtree('/tmp/t_apps_mid', ignore_errors=True); shutil.copytree(SRC, '/tmp/t_apps_mid'); M = Season('/tmp/t_apps_mid', 2027, seed=21, feed=True); M.run(until=datetime.date(2027, 12, 3)); M.pub.commit()
        os.environ['GMGAME_SAVE'] = '/tmp/t_apps_mid'
        from app import create_app; c = create_app().test_client(); db = M.pub
        fresh = db.execute("select id from sched where date='2027-12-03' and status='final' limit 1").fetchone()[0] if db.execute("select 1 from sched where date='2027-12-03' and status='final'").fetchone() else db.execute("select id from sched where date='2027-12-02' and status='final' limit 1").fetchone()[0]
        old = db.execute("select id from sched where date='2027-11-20' and status='final' limit 1").fetchone()[0]
        self.assertIn('posted one to two days after', c.get(f'/ref/pbp/{fresh}').get_data(as_text=True)); self.assertNotIn('posted one to two days after', c.get(f'/ref/pbp/{old}').get_data(as_text=True))
        self.assertIn('Game feed', c.get(f'/courtside/game/{fresh}').get_data(as_text=True)); os.environ['GMGAME_SAVE'] = DEMO
    def test_pages_do_not_import_hidden_modules(self):
        import ast, glob
        for f in glob.glob('app/**/*.py', recursive=True) + glob.glob('pubstats/**/*.py', recursive=True):
            for n in ast.walk(ast.parse(open(f).read())):
                mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ''] if isinstance(n, ast.ImportFrom) else []
                for m in mods: self.assertFalse(m.startswith(('ingest', 'engine')), f'{f} imports {m}')
        for f in glob.glob('pubstats/**/*.py', recursive=True): self.assertNotIn('private.db', open(f).read())
if __name__ == '__main__': unittest.main()
