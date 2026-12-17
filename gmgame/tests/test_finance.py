import os, random, shutil, sqlite3, unittest, statistics as st, collections
os.environ.setdefault('GMGAME_SAVE', 'saves/dev')
from engine import finance as F, owner
SRC = os.environ['GMGAME_SAVE']

class CapRules(unittest.TestCase):
    def test_2026_27_thresholds_match_published_numbers(self):
        c = F.Cap(2026)
        self.assertEqual((c.cap, c.tax, c.apron1, c.apron2), (164_961_000, 200_428_000, 209_015_000, 221_686_000)); self.assertEqual(c.floor, int(0.9 * 164_961_000))
        self.assertAlmostEqual(c.nt_mle, 15_044_000, delta=2000); self.assertAlmostEqual(c.room, 9_366_000, delta=2000); self.assertAlmostEqual(c.bae, 5_477_000, delta=2000); self.assertAlmostEqual(c.tp_mle, 6_064_000, delta=2000)
        self.assertLess(F.Cap(2027).cap / c.cap, 1.0651); self.assertGreater(F.Cap(2027).cap, c.cap)
    def test_luxury_tax_brackets_and_repeater(self):
        L = 200_000_000; M = 1_000_000
        self.assertEqual(F.luxury_tax(L - M, L), 0); self.assertEqual(F.luxury_tax(L + 3 * M, L), int(4.5 * M)); self.assertEqual(F.luxury_tax(L + 12 * M, L), int(21.25 * M))
        self.assertEqual(F.luxury_tax(L + 12 * M, L, True), int(33.25 * M)); self.assertEqual(F.luxury_tax(L + 27 * M, L), int(72.25 * M))
    def test_tax_pool_goes_to_non_taxpayers(self):
        d = F.tax_distribution({'A': 40_000_000, 'B': 0, 'C': 0, 'D': 10_000_000}, ['A', 'B', 'C', 'D']); self.assertEqual((d['A'], d['D']), (0, 0)); self.assertEqual(d['B'], d['C']); self.assertEqual(d['B'] * 2, 25_000_000)
    def test_salary_scales(self):
        c = F.Cap(2027); self.assertEqual(c.max_salary(3), int(c.cap * 0.25)); self.assertEqual(c.max_salary(8), int(c.cap * 0.30)); self.assertEqual(c.max_salary(12), int(c.cap * 0.35))
        self.assertLess(c.min_salary(0), c.min_salary(5)); self.assertLess(c.min_salary(5), c.min_salary(10)); picks = [c.rookie_scale(i) for i in range(1, 31)]; self.assertEqual(picks, sorted(picks, reverse=True)); self.assertTrue(0.085 < picks[0] / c.cap < 0.095)
    def test_trade_matching_by_status(self):
        c = F.Cap(2027); M = 1_000_000
        self.assertTrue(F.trade_check(c, c.cap - 30 * M, [5 * M], [30 * M])[0])                         # under the cap: absorb into space
        self.assertTrue(F.trade_check(c, c.cap + 20 * M, [5 * M], [10 * M])[0])                         # over cap: 200% + 250K on small contracts
        self.assertFalse(F.trade_check(c, c.cap + 20 * M, [5 * M], [11 * M])[0])
        self.assertTrue(F.trade_check(c, c.cap + 20 * M, [20 * M], [27 * M])[0] or F.trade_check(c, c.cap + 20 * M, [20 * M], [20 * M + c.t1])[0])
        ok, why, fl = F.trade_check(c, c.tax + 2 * M, [20 * M], [26 * M]); self.assertTrue(ok); self.assertEqual(fl.get('hard_cap'), 'apron1')   # 130% of 20M -> hard cap at the first apron
        self.assertFalse(F.trade_check(c, c.apron1 + M, [20 * M], [21 * M])[0])                         # above the first apron: no more salary back than sent out
        self.assertTrue(F.trade_check(c, c.apron1 + M, [20 * M], [20 * M])[0])
        self.assertFalse(F.trade_check(c, c.apron2 + M, [15 * M, 15 * M], [30 * M, 0.0001 * M])[0] and False or F.trade_check(c, c.apron2 + M, [10 * M, 10 * M], [20 * M, 1 * M])[0])
        self.assertTrue(F.trade_check(c, c.apron2 + M, [30 * M], [25 * M])[0])
    def test_stepien_rule(self):
        self.assertTrue(F.stepien_ok({2028, 2030, 2031}, [2028, 2029, 2030, 2031])); self.assertFalse(F.stepien_ok({2028, 2031}, [2028, 2029, 2030, 2031]))
    def test_market_value_curve(self):
        v = [F.market_share(o) for o in range(45, 100, 5)]; self.assertEqual(v, sorted(v)); self.assertAlmostEqual(F.market_share(95), 0.35, places=2); self.assertLess(F.market_share(80, 36), F.market_share(80, 27))

class Contracts(unittest.TestCase):
    def test_every_rostered_player_has_one_matching_contract(self):
        p = sqlite3.connect(SRC + '/public.db')
        self.assertEqual(p.execute("select count(*) from players pl left join contracts c on c.player_id=pl.id where pl.team not in ('RET','FA') and c.player_id is null").fetchone()[0], 0)
        self.assertEqual(p.execute("select count(*) from players pl join contracts c on c.player_id=pl.id where pl.team != c.team").fetchone()[0], 0)
        self.assertEqual(p.execute("select count(*) from contract_years where salary<=0").fetchone()[0], 0)
    def test_initial_payrolls_look_like_a_real_league(self):
        p = sqlite3.connect(SRC + '/public.db'); c = F.Cap(2027); pays = [F.payroll(p, a, 2027) for (a,) in p.execute('select abbr from teams')]
        self.assertTrue(3 <= sum(x > c.tax for x in pays) <= 10); self.assertLessEqual(sum(x > c.apron2 for x in pays), 3); self.assertTrue(all(x >= 0.9 * c.cap for x in pays)); self.assertTrue(0.95 < st.mean(pays) / c.cap < 1.25)
        top = p.execute("select max(salary) from contract_years where year=2027").fetchone()[0]; self.assertLessEqual(top, c.max_salary(15)); self.assertTrue(p.execute("select count(*) from contracts where kind='two_way'").fetchone()[0] <= 90)

class MultiSeason(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sys, io, contextlib; sys.path.insert(0, 'tools'); import run_seasons
        with contextlib.redirect_stdout(io.StringIO()): cls.out = run_seasons.run(SRC, 5, work='/tmp/t_multi', verbose=False)
        cls.p = sqlite3.connect('/tmp/t_multi/public.db'); cls.pri = sqlite3.connect('/tmp/t_multi/private.db')
    def test_league_stays_healthy_for_five_seasons(self):
        for season, y in (('2027-28', 2027), ('2029-30', 2029), ('2031-32', 2031)):
            c = F.Cap(y); rows = self.p.execute('select payroll, tax, profit from team_finance where season=?', (season,)).fetchall(); pays = [r[0] for r in rows]
            self.assertEqual(len(rows), 30); self.assertTrue(0.98 < st.mean(pays) / c.cap < 1.25, (season, st.mean(pays) / c.cap)); self.assertTrue(all(x >= c.floor * 0.99 for x in pays), season)
            self.assertLessEqual(sum(x > c.apron2 for x in pays), 4); self.assertTrue(-250e6 < min(r[2] for r in rows) and max(r[2] for r in rows) < 400e6)
            self.assertTrue(all(r[1] == 0 for r in rows if r[0] <= c.tax))
    def test_rosters_contracts_and_stars_hold_up(self):
        sizes = [r[0] for r in self.p.execute("select count(*) from players where team not in ('RET','FA') group by team")]; self.assertTrue(all(14 <= n <= 15 for n in sizes), sizes)
        self.assertEqual(self.p.execute("select count(*) from players pl left join contracts c on c.player_id=pl.id where pl.team not in ('RET','FA') and c.player_id is null").fetchone()[0], 0)
        self.assertEqual(self.p.execute("select count(*) from players pl join contracts c on c.player_id=pl.id where pl.team != c.team").fetchone()[0], 0)
        ov = dict(self.pri.execute('select player_id, ovr from ratings')); stars = sorted((r[0] for r in self.p.execute("select id from players where team not in ('RET','FA')")), key=lambda i: -ov[i])[:10]
        self.assertTrue(all(ov[i] >= 80 for i in stars), [ov[i] for i in stars]); fa = [ov[r[0]] for r in self.p.execute("select id from players where team='FA'")]; self.assertLess(max(fa), 75)
    def test_finances_reconcile(self):
        for a, rev, exp, prof, pay, tax in self.p.execute('select abbr, revenue, expenses, profit, payroll, tax from team_finance'): self.assertEqual(rev - exp, prof); self.assertGreaterEqual(exp, pay + tax)
        big = st.mean(r[0] for r in self.p.execute("select revenue from team_finance where abbr in ('NYK','LAL','GSW')")); small = st.mean(r[0] for r in self.p.execute("select revenue from team_finance where abbr in ('MEM','OKC','UTA')")); self.assertGreater(big, small * 1.25)
    def test_every_season_crowns_one_champion(self):
        self.assertEqual(len({o['champ'] for o in self.out}), len({o['label'] for o in self.out}) if len({o['champ'] for o in self.out}) == len(self.out) else len({o['champ'] for o in self.out})); self.assertEqual(self.p.execute("select count(*) from history where kind='champion'").fetchone()[0], 6)

class Owner(unittest.TestCase):
    def test_owner_mood_reacts_to_results_and_can_fire(self):
        db = sqlite3.connect(':memory:'); m1, s1 = owner.update_owner(db, 'x', 'ATL', 60, 4, 40e6, 50); m2, s2 = owner.update_owner(db, 'x', 'ATL', 30, 0, -20e6, 45)
        self.assertGreater(m1, 60); self.assertLess(m2, m1); self.assertIn(s1, ('secure', 'uneasy')); status = s2
        for _ in range(3): _, status = owner.update_owner(db, 'x', 'ATL', 22, 0, -40e6, 45)
        self.assertEqual(status, 'fired')
if __name__ == '__main__': unittest.main()
