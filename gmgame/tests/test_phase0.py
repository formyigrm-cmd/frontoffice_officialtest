import os, re, ast, glob, sqlite3, unittest, collections
os.environ.setdefault('GMGAME_SAVE', 'saves/dev')
from app import create_app
ROOT = os.path.dirname(os.path.dirname(__file__)); SAVE = os.environ['GMGAME_SAVE']
FORBIDDEN_COLS = {'ovr', 'overall', 'rating', 'ratings', 'baseline', 'potential'}
LEAK_PATTERNS = [r'\bovr\b', r'\boverall\b', r'\brating', r'\bbaseline\b', r'\b(?:PG|SG|SF|PF|C) \d{2}\b', r'private\.db', r'\bOVR\b']
def pub(): return sqlite3.connect(SAVE + '/public.db')
def pri(): return sqlite3.connect(SAVE + '/private.db')

class Leaks(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.c = create_app().test_client(); cls.db = pub()
    def test_public_schema_has_no_hidden_columns(self):
        for (t,) in self.db.execute("select name from sqlite_master where type='table'"):
            cols = {r[1].lower() for r in self.db.execute(f'pragma table_info({t})')}
            self.assertFalse(cols & FORBIDDEN_COLS, f'{t}: {cols & FORBIDDEN_COLS}'); self.assertNotIn(t.lower(), FORBIDDEN_COLS)
    def test_app_never_touches_private(self):
        for f in glob.glob(os.path.join(ROOT, 'app', '**', '*.py'), recursive=True):
            src = open(f).read()
            for n in ast.walk(ast.parse(src)):
                mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ''] if isinstance(n, ast.ImportFrom) else []
                for m in mods: self.assertFalse(m.startswith(('ingest', 'engine')), f'{f} imports {m}')
            self.assertNotIn('private.db', src.replace('never import or open private.db', ''), f)
    def test_crawl_every_page_for_leaks(self):
        urls = ['/', '/standings', '/standings?v=West', '/standings?v=League', '/leaders', '/search?q=an'] + [f'/team/{r[0]}' for r in self.db.execute('select abbr from teams')] + [f'/player/{r[0]}' for r in self.db.execute('select id from players')]
        for u in urls:
            r = self.c.get(u); self.assertEqual(r.status_code, 200, u); html = r.get_data(as_text=True)
            for pat in LEAK_PATTERNS: self.assertIsNone(re.search(pat, html), f'{u} matches {pat}')
        self.assertEqual(self.c.get('/saves/dev/private.db').status_code, 404)

class Data(unittest.TestCase):
    def test_league_shape(self):
        q = lambda s: pub().execute(s).fetchone()[0]
        self.assertEqual(q('select count(*) from teams'), 30); self.assertEqual(q('select count(*) from players'), 445)
        self.assertEqual(q("select count(*) from players where status='signed'"), 70)
        sizes = dict(pub().execute('select team,count(*) from players group by team').fetchall())
        self.assertTrue(all(13 <= v <= 18 for v in sizes.values()), sizes)
    def test_owner_standings(self):
        db = pub()
        order = lambda conf: [r[0] for r in db.execute('select abbr from teams where conf=? order by seed', (conf,))][:6]
        self.assertEqual(order('East'), ['NYK', 'CLE', 'PHI', 'IND', 'ATL', 'TOR'])
        self.assertEqual(order('West'), ['LAL', 'DAL', 'MEM', 'NOP', 'HOU', 'OKC'])
        self.assertEqual(db.execute("select w from teams where abbr='NYK'").fetchone()[0], 61)
        self.assertEqual(db.execute('select sum(w), sum(l) from teams').fetchone(), (1230, 1230))
        self.assertTrue(all(w + l == 82 for w, l in db.execute('select w,l from teams')))
        self.assertTrue(all(w >= 14 for (w,) in db.execute('select w from teams')))
    def test_bj_island(self):
        r = pub().execute("select pts,reb,ast from players join season_stats on id=player_id where name='BJ Island'").fetchone()
        self.assertEqual(r, (18.0, 7.0, 6.0))
        self.assertEqual(pri().execute("select v from traits where k='trade_perception'").fetchone()[0], 'overvalued_by_bad_teams_only')
        top = pub().execute("select name,pts from players join season_stats on id=player_id where players.team='MEM' and name!='BJ Island' order by pts desc limit 1").fetchone()
        self.assertLess(top[1], 27)
    def test_reattribution_is_even_and_conserving(self):
        rows = pri().execute("select game_id,player,pts_before,pts_after,ast_before,ast_after from reattribution").fetchall()
        g = collections.defaultdict(list)
        for r in rows: g[r[0]].append(r)
        self.assertGreaterEqual(len(g), 20)
        for gid, rs in g.items():
            self.assertEqual(sum(r[2] for r in rs), sum(r[3] for r in rs)); self.assertEqual(sum(r[4] for r in rs), sum(r[5] for r in rs))
            for r in rs:
                if r[1] != 'BJ Island': self.assertLessEqual(r[3] - r[2], 9, (gid, r)); self.assertLessEqual(r[3], 48, (gid, r))
    def test_names_unique_and_distinct_ids(self):
        names = [r[0] for r in pub().execute('select name from players where status="signed"')]
        self.assertEqual(len(names), len(set(names)))
        allp = [r[0] for r in pub().execute('select id from players')]; self.assertEqual(len(allp), len(set(allp)))
    def test_defensive_identity_tags(self):
        db = pri(); tags = dict(db.execute("select abbr||k, v from team_profile where k in ('coach_philosophy','defense_tag')").fetchall())
        self.assertEqual(tags['ATLcoach_philosophy'], 'defense_first'); self.assertEqual(tags['TORdefense_tag'], 'elite')
if __name__ == '__main__': unittest.main()
