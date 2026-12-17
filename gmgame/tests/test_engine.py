import os, random, sqlite3, statistics as st, collections, unittest, shutil, time
os.environ.setdefault('GMGAME_SAVE', 'saves/dev')
from engine.league import load, run_season, make_schedule
from engine.sim import simulate, C
from engine import progression, draftgen, names
from engine.attrs import synthetic_baseline, derive
SAVE = os.environ['GMGAME_SAVE']

class SimInvariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.teams, cls.meta, cls.base = load(SAVE); cls.sched = make_schedule(cls.meta, random.Random(5))
    def test_deterministic(self):
        a = simulate(self.teams['ATL'], self.teams['NYK'], random.Random(42)); b = simulate(self.teams['ATL'], self.teams['NYK'], random.Random(42))
        self.assertEqual(a, b)
    def test_box_score_invariants(self):
        rng = random.Random(8)
        for h, a in self.sched[:250]:
            b = simulate(self.teams[h], self.teams[a], rng); self.assertNotEqual(b['score'][0], b['score'][1], 'games cannot end tied')
            for i, rows in enumerate(b['teams']):
                opp = b['teams'][1 - i]
                self.assertEqual(sum(r['pts'] for r in rows), b['score'][i]); self.assertAlmostEqual(sum(r['min'] for r in rows), 240 + 25 * b['ot'], delta=2.0)
                self.assertEqual(sum(r['pm'] for r in rows), 5 * (b['score'][i] - b['score'][1 - i]))
                for r in rows:
                    self.assertEqual(r['pts'], 2 * (r['fgm'] - r['tpm']) + 3 * r['tpm'] + r['ftm'], r)
                    self.assertTrue(0 <= r['tpm'] <= r['tpa'] and r['tpm'] <= r['fgm'] <= r['fga'] and 0 <= r['ftm'] <= r['fta'] and r['tpa'] <= r['fga'], r)
                    self.assertTrue(r['pf'] <= 6 and 0 < r['min'] <= 52 and r['pts'] <= 90 and min(r['reb'], r['ast'], r['stl'], r['blk'], r['tov']) >= 0, r)
                self.assertLessEqual(sum(r['ast'] for r in rows), sum(r['fgm'] for r in rows)); self.assertLessEqual(sum(r['stl'] for r in rows), sum(r['tov'] for r in opp))
                self.assertLessEqual(sum(r['blk'] for r in rows), sum(r['fga'] - r['fgm'] for r in opp))
    def test_speed(self):
        rng = random.Random(1); t0 = time.time()
        for h, a in self.sched[:150]: simulate(self.teams[h], self.teams[a], rng)
        self.assertLess(time.time() - t0, 3.0, 'full season (1230 games) must stay well under a minute')

class Calibration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.teams, cls.meta, cls.base = load(SAVE); cls.tot, cls.ttot = run_season(cls.teams, cls.meta, seed=77)
    def test_team_scoring_matches_baseline(self):
        mae = st.mean(abs(t['pfor'] / t['g'] - self.meta[a]['ppg']) for a, t in self.ttot.items()); self.assertLess(mae, 2.4, mae)
        mae_o = st.mean(abs(t['pa'] / t['g'] - self.meta[a]['opp']) for a, t in self.ttot.items()); self.assertLess(mae_o, 2.4, mae_o)
    def test_player_lines_track_baseline(self):
        xs, ys = [], []
        for pid, c in self.tot.items():
            b = self.base.get(pid)
            if b and b['mpg'] >= 20: xs.append(b['pts']); ys.append(c['pts'] / c['gp'])
        mx, my = st.mean(xs), st.mean(ys); r = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (len(xs) * st.pstdev(xs) * st.pstdev(ys))
        self.assertGreater(r, 0.93, r); self.assertLess(abs(mx - my), 1.3)
    def test_wins_follow_targets(self):
        t = [self.meta[a]['w'] for a in self.meta]; s = [self.ttot[a]['w'] for a in self.meta]; mt, ms = st.mean(t), st.mean(s)
        r = sum((x - mt) * (y - ms) for x, y in zip(t, s)) / (len(t) * st.pstdev(t) * st.pstdev(s)); self.assertGreater(r, 0.82, r)
    def test_league_norms(self):
        g = sum(t['g'] for t in self.ttot.values()); per = lambda k: sum(t[k] for t in self.ttot.values()) / g
        self.assertTrue(100 < per('pfor') < 125); self.assertTrue(0.40 < per('fgm') / per('fga') < 0.50); self.assertTrue(0.31 < per('tpm') / per('tpa') < 0.39)
        self.assertTrue(17 < per('pf') < 23); self.assertTrue(96 < per('poss') < 108)

class Progression(unittest.TestCase):
    def test_age_curve_and_retirement(self):
        rng = random.Random(1); mean = lambda age, ovr=70, pot=80: st.mean(progression.yearly_delta(age, ovr, pot, rng) for _ in range(3000))
        self.assertGreater(mean(20, 60, 78), 3.0); self.assertGreater(mean(24, 72, 80), 0.3); self.assertLess(mean(31, 80, 80), -0.8); self.assertLess(mean(35, 80, 80), -2.5)
        self.assertLess(progression.retire_prob(30, 80), 0.01); self.assertGreater(progression.retire_prob(37, 60), 0.7)
        self.assertLess(progression.retire_prob(36, 95), progression.retire_prob(36, 62))
    def test_scoring_guard_becomes_playmaker(self):
        rng = random.Random(3); b = dict(gp=80, mpg=34, pts=26, reb=4, ast=3.5, stl=1.2, blk=.3, tov=2.6, fg=46, tp=37, ft=85, ts=60, usg=30, ortg=None, drtg=None)
        a = derive('x', 'SG', 85, b); self.assertTrue(a['scoring_guard']); u0, ast0, p30 = a['u'], a['ast_w'], a['p3_share']
        for age in range(26, 37): progression.apply(a, -0.5 if age > 30 else 0.3, age, rng)
        self.assertGreater(a['ast_w'] / ast0, 1.6); self.assertLess(a['u'] / u0, 0.92); self.assertLess(a['p3_share'], p30); self.assertEqual(a['pos'], 'PG')
        wing = derive('y', 'SF', 85, dict(b, pos='SF') if False else b); wing['pos'] = 'SF'; wing['scoring_guard'] = False; a0 = wing['ast_w']
        for age in range(26, 37): progression.apply(wing, 0.0, age, rng)
        self.assertLess(wing['ast_w'] / a0, 1.35)
    def test_iq_improves_athleticism_fades(self):
        rng = random.Random(4); b = dict(gp=80, mpg=32, pts=14, reb=6, ast=3, stl=1.6, blk=1.0, tov=2, fg=46, tp=35, ft=75, ts=56, usg=19, ortg=None, drtg=None); a = derive('z', 'SF', 70, b); t0, s0 = a['tov_r'], a['stl_w']
        for age in range(24, 34): progression.apply(a, 0.0, age, rng)
        self.assertLess(a['tov_r'], t0); self.assertLess(a['stl_w'], s0)

class Draft(unittest.TestCase):
    def test_lottery_odds(self):
        rng = random.Random(9); first = collections.Counter(); teams = [f't{i}' for i in range(14)]
        for _ in range(20000): first[draftgen.lottery(rng, teams)[0]] += 1
        self.assertAlmostEqual(first['t0'] / 20000, 0.14, delta=0.012); self.assertAlmostEqual(first['t13'] / 20000, 0.005, delta=0.003)
        o = draftgen.lottery(rng, teams); self.assertEqual(sorted(o), sorted(teams)); self.assertEqual(o[4:], teams[4:][:len(o) - 4] if False else [t for t in teams if t not in o[:4]])
    def test_generational_prospects_are_extremely_rare_and_hype_is_not_destiny(self):
        rng = random.Random(10); gen = fake = 0; N = 800; taken = set()
        for y in range(N):
            cls, f = draftgen.generate_class(rng, 2030 + y % 5, taken); gen += f['generational']; fake += f['fake_hype']; self.assertGreaterEqual(len(cls), 90)
            if f['generational']: self.assertGreaterEqual(cls[0]['pot'], 90)
            top = [p for p in cls if p['hype'] == 'generational' and not p['truth_generational']]
            for p in top: self.assertLess(p['pot'], 92)                      # hyped, but not truly generational
            self.assertGreaterEqual(cls[0]['pot'] if not f['generational'] else 90, 70)
        self.assertLess(gen / N, 0.045); self.assertGreater(gen / N, 0.010); self.assertTrue(0.15 < fake / N < 0.30)
    def test_names_unique_realistic(self):
        rng = random.Random(2); taken = set(); out = []
        for _ in range(3000): n = names.make_name(rng, taken); taken.add(n); out.append(n)
        self.assertEqual(len(out), len(set(out))); self.assertTrue(all(n.lower() not in names.REAL for n in out)); self.assertTrue(all(' ' in n and len(n) < 28 for n in out))

class LongRun(unittest.TestCase):
    def test_ten_year_league_stability(self):
        import sys; sys.path.insert(0, 'tools'); import audit_progression as ap, io, contextlib
        with contextlib.redirect_stdout(io.StringIO()): hist = ap.main(SAVE, 8, work='/tmp/prog_test')
        for h in hist: self.assertEqual(h['n'], 450); self.assertTrue(25 <= h['age'] <= 28.5, h['age']); self.assertTrue(10 <= h['n85'] <= 45, h['n85']); self.assertLessEqual(h['oldest'], 41)
        self.assertGreater(hist[-1]['top10'], 85); self.assertGreater(min(h['young'] for h in hist), 50)
if __name__ == '__main__': unittest.main()
