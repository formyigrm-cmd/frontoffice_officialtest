import os, shutil, datetime, collections, unittest, random, statistics as st, sqlite3
from engine.season import Season, COUNT_KINDS
from engine import calendar as cal
from engine.standings import records, rank_conference
SRC = os.environ.get('GMGAME_SAVE', 'saves/dev'); ONE = datetime.timedelta(days=1)
def fresh(path, seed=5):
    shutil.rmtree(path, ignore_errors=True); shutil.copytree(SRC, path); return Season(path, 2027, seed=seed)

class FullSeason(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.S = fresh('/tmp/t_season'); cls.S.run(); cls.q = lambda self, sql, *a: cls.S.pub.execute(sql, a).fetchall(); cls.D = cls.S.dates
        cls.games = [dict(r) for r in cls.S.pub.execute('select * from sched')]
    def test_every_team_plays_82_and_balanced_home_away(self):
        n = collections.Counter(); h = collections.Counter()
        for g in self.games:
            if g['kind'] in COUNT_KINDS: n[g['home']] += 1; n[g['away']] += 1; h[g['home']] += 1
        self.assertEqual(set(n.values()), {82}); self.assertTrue(all(39 <= v <= 43 for v in h.values()), h)
    def test_no_team_twice_a_day_and_calendar_rules(self):
        seen = collections.Counter()
        for g in self.games: seen[(g['date'], g['home'])] += 1; seen[(g['date'], g['away'])] += 1
        self.assertEqual(max(seen.values()), 1)
        dates = {g['date'] for g in self.games}
        for d in self.D.asb: self.assertNotIn(d.isoformat(), dates, 'All-Star break must be empty')
        self.assertNotIn('2027-12-24', dates); xmas = [g for g in self.games if g['date'] == '2027-12-25']; self.assertEqual(len(xmas), 5)
        for d in {g['date'] for g in self.games}:                                           # LAL/LAC share an arena
            self.assertLessEqual(sum(1 for g in self.games if g['date'] == d and g['home'] in ('LAL', 'LAC')), 1, d)
        self.assertEqual(min(dates), '2027-10-19'); self.assertTrue(datetime.date.fromisoformat('2027-10-19').weekday() == 1)
    def test_rest_travel_limits(self):
        per = collections.defaultdict(list)
        for g in self.games:
            if g['kind'] != 'playoff': per[g['home']].append((g['date'], 'H')); per[g['away']].append((g['date'], 'A'))
        for t, lst in per.items():
            lst.sort(); ds = [datetime.date.fromisoformat(d) for d, _ in lst]; s = set(ds)
            b2b = sum(1 for d in ds if d + ONE in s); self.assertLessEqual(b2b, 24, (t, b2b))
            self.assertEqual(sum(1 for d in ds if d + ONE in s and d + 2 * ONE in s), 0, f'{t} has a 3-in-3')
            runA = runH = mA = mH = 0
            for _, k in lst: runA = runA + 1 if k == 'A' else 0; runH = runH + 1 if k == 'H' else 0; mA, mH = max(mA, runA), max(mH, runH)
            self.assertLessEqual(mA, 11, (t, 'road trip')); self.assertLessEqual(mH, 13, (t, 'homestand'))
    def test_nba_cup_structure(self):
        groups = collections.defaultdict(list)
        for r in self.q('select grp, abbr from cup_groups'): groups[r[0]].append(r[1])
        self.assertEqual(sorted(groups), ['EA', 'EB', 'EC', 'WA', 'WB', 'WC']); self.assertTrue(all(len(v) == 5 for v in groups.values()))
        for g, ts in groups.items():
            self.assertEqual(len({self.S.conf[t] for t in ts}), 1)
            gg = [x for x in self.games if x['kind'] == 'cup_group' and x['note'] == g]; self.assertEqual(len(gg), 10)
            for t in ts:
                self.assertEqual(sum(1 for x in gg if t in (x['home'], x['away'])), 4); self.assertEqual(sum(1 for x in gg if x['home'] == t), 2)
            self.assertEqual(len({frozenset((x['home'], x['away'])) for x in gg}), 10)
        qf = [x for x in self.games if x['kind'] == 'cup_qf']; sf = [x for x in self.games if x['kind'] == 'cup_sf']; fin = [x for x in self.games if x['kind'] == 'cup_final']
        self.assertEqual((len(qf), len(sf), len(fin)), (4, 2, 1)); self.assertEqual(fin[0]['counts'], 0); self.assertTrue(fin[0]['neutral'] and all(x['neutral'] for x in sf))
        self.assertEqual(fin[0]['date'], '2027-12-11'); self.assertTrue(all(x['counts'] == 1 for x in qf + sf))
        wins = {}
        for g in self.games:
            if g['kind'] == 'cup_group': w = g['home'] if g['hs'] > g['as_'] else g['away']; wins[(g['note'], w)] = wins.get((g['note'], w), 0) + 1
        qteams = {t for x in qf for t in (x['home'], x['away'])}
        for g, ts in groups.items(): self.assertIn(max(ts, key=lambda t: wins.get((g, t), 0)), qteams) if sum(1 for t in ts if wins.get((g, t), 0) == max(wins.get((g, u), 0) for u in ts)) == 1 else None
        self.assertEqual(len(qteams), 8); self.assertEqual(sum(1 for t in qteams if self.S.conf[t] == 'East'), 4)
        aw = {r['kind']: r for r in self.q("select * from awards where kind='cup_mvp'")}; champ = max(fin, key=lambda x: 0)['home'] if fin[0]['hs'] > fin[0]['as_'] else fin[0]['away']
        self.assertEqual(aw['cup_mvp']['team'], champ); self.assertEqual(len(self.q("select * from awards where kind='cup_all_tournament'")), 5)
    def test_play_in(self):
        pi = [x for x in self.games if x['kind'] == 'playin']; self.assertEqual(len(pi), 6)
        for conf, cn in (('E', 'East'), ('W', 'West')):
            pre = {r['pre']: r['team'] for r in self.q('select pre, team from seeds where conf=?', cn)}; final = {r['seed']: r['team'] for r in self.q('select seed, team from seeds where conf=?', cn)}
            g78, g910, g8 = (next(x for x in pi if x['series'] == f'PI-{conf}-{k}') for k in ('78', '910', '8'))
            self.assertEqual({g78['home'], g78['away']}, {pre[7], pre[8]}); self.assertEqual(g78['home'], pre[7]); self.assertEqual({g910['home'], g910['away']}, {pre[9], pre[10]}); self.assertEqual(g910['home'], pre[9])
            w78 = g78['home'] if g78['hs'] > g78['as_'] else g78['away']; l78 = g78['away'] if w78 == g78['home'] else g78['home']; w910 = g910['home'] if g910['hs'] > g910['as_'] else g910['away']
            self.assertEqual({g8['home'], g8['away']}, {l78, w910}); self.assertEqual(g8['home'], l78)                       # loser of 7-8 hosts the 8-seed game
            w8 = g8['home'] if g8['hs'] > g8['as_'] else g8['away']; self.assertEqual((final[7], final[8]), (w78, w8))
            self.assertEqual({final[s] for s in range(1, 7)}, {pre[s] for s in range(1, 7)}); self.assertEqual(len(final), 15)
            self.assertEqual(self.q("select count(*) from series where conf=? and round=1", cn)[0][0], 4)
    def test_playoff_series_rules(self):
        series = {r['id']: dict(r) for r in self.q('select * from series')}; self.assertEqual(len(series), 15)
        self.assertEqual(sum(1 for s in series.values() if s['round'] == 1), 8); first = datetime.date.fromisoformat
        for sid, s in series.items():
            gs = sorted([x for x in self.games if x['series'] == sid], key=lambda x: x['game_no']); self.assertTrue(4 <= len(gs) <= 7, (sid, len(gs)))
            self.assertEqual([x['game_no'] for x in gs], list(range(1, len(gs) + 1)))
            hw = sum(1 for x in gs if (x['home'] if x['hs'] > x['as_'] else x['away']) == s['hi']); lw = len(gs) - hw
            self.assertEqual((hw, lw), (s['hi_w'], s['lo_w'])); self.assertEqual(max(hw, lw), 4); self.assertEqual(s['winner'], s['hi'] if hw == 4 else s['lo'])
            for x in gs: self.assertEqual(x['home'], s['hi'] if x['game_no'] in (1, 2, 5, 7) else s['lo'], (sid, x['game_no']))        # 2-2-1-1-1
            for a, b in zip(gs, gs[1:]): self.assertEqual((first(b['date']) - first(a['date'])).days, 2, sid)                           # a game every two days
            self.assertTrue(all(x['kind'] == 'playoff' for x in gs))
        r1 = sorted([s for s in series.values() if s['round'] == 1 and s['conf'] == 'East'], key=lambda s: s['id'])
        seeds = {r['team']: r['seed'] for r in self.q("select * from seeds where conf='East'")}; self.assertEqual([(seeds[s['hi']], seeds[s['lo']]) for s in r1], [(1, 8), (4, 5), (3, 6), (2, 7)])
        starts = [first(series[f'E1{k}']['start']) for k in range(1, 5)]; self.assertEqual({d.weekday() % 2 for d in starts[0::2]} & {d.weekday() % 2 for d in starts[1::2]}, set())
        fin = series['F41']; self.assertEqual(fin['round'], 4); self.assertEqual({fin['hi'], fin['lo']}, {series['E31']['winner'], series['W31']['winner']})
        for nxt, feeders in (('E21', ('E11', 'E12')), ('E22', ('E13', 'E14')), ('E31', ('E21', 'E22')), ('W21', ('W11', 'W12')), ('W31', ('W21', 'W22'))): self.assertEqual({series[nxt]['hi'], series[nxt]['lo']}, {series[f]['winner'] for f in feeders})
    def test_box_scores_reconcile_with_scores(self):
        rows = self.q('select s.id, s.home, s.away, s.hs, s.as_, s.ot, b.team, sum(b.pts) p, sum(b.min) m, sum(b.pm) pm from sched s join box b on b.game_id=s.id group by s.id, b.team')
        self.assertEqual(len(rows), 2 * len(self.games))
        for r in rows:
            exp = r['hs'] if r['team'] == r['home'] else r['as_']; self.assertEqual(r['p'], exp); self.assertAlmostEqual(r['m'], 240 + 25 * r['ot'], delta=3.0)
        self.assertEqual(self.q("select count(*) from box where pts>90 or pf>6 or min>56 or fgm>fga or ftm>fta or tpm>tpa")[0][0], 0)
        self.assertEqual(self.q("select count(*) from sched where hs=as_")[0][0], 0)
    def test_injuries_and_rest(self):
        n = self.q('select count(*) from injuries')[0][0]; self.assertTrue(250 < n < 1300, n)
        inj = self.S.pri.execute('select pid, start, total from injuries_true').fetchall(); viol = 0; checked = 0
        team_of = {r[0]: r[1] for r in self.S.pub.execute('select id, team from players')}
        for pid, start, total in inj[:300]:
            if total < 4: continue
            gs = self.q("select s.id from sched s where s.date>? and (s.home=? or s.away=?) and s.status='final' order by s.date, s.id limit ?", start, team_of[pid], team_of[pid], total - 1)
            for g in gs: viol += self.S.pub.execute('select count(*) from box where game_id=? and pid=?', (g[0], pid)).fetchone()[0]; checked += 1
        self.assertLessEqual(viol, max(3, 0.03 * checked), (viol, checked))
        self.assertGreater(self.q("select count(*) from dnp where reason='rest'")[0][0], 10)
        self.assertEqual(self.q("select count(*) from injuries where status not in ('Out','Day-to-day','Cleared')")[0][0], 0)
    def test_stats_look_like_a_real_season(self):
        tot, ttot = self.S.totals(); lead = sorted(((c['pts'] / c['gp'], p) for p, c in tot.items() if c['gp'] >= 50), reverse=True)[:5]
        self.assertTrue(24 <= lead[0][0] <= 36, lead); ppg = st.mean(t['pfor'] / t['g'] for t in ttot.values()); self.assertTrue(105 < ppg < 122, ppg)
        self.assertTrue(all(t['g'] == 82 for t in ttot.values())); self.assertEqual(sum(t['w'] for t in ttot.values()), 1230)
        self.assertTrue(all(c['gp'] <= 90 for c in tot.values()))
    def test_champion_and_events(self):
        ch = self.q("select text from history where season='2027-28' and kind='champion'"); self.assertEqual(len(ch), 1)
        kinds = {r[0] for r in self.q('select distinct kind from events')}; self.assertTrue({'injury', 'cup', 'series', 'champion', 'playoffs', 'season'} <= kinds, kinds)
    def test_no_hidden_data_in_public_season_tables(self):
        for (t,) in self.q("select name from sqlite_master where type='table'"):
            cols = {r[1].lower() for r in self.S.pub.execute(f'pragma table_info({t})')}; self.assertFalse(cols & {'ovr', 'overall', 'rating', 'baseline', 'potential', 'pot', 'attrs'}, t)

class Resume(unittest.TestCase):
    def test_stop_and_resume_matches_straight_run(self):
        A = fresh('/tmp/t_resume_a', seed=9); A.run()
        B = fresh('/tmp/t_resume_b', seed=9); B.run(until=datetime.date(2028, 1, 10)); B.pub.commit(); B.pri.commit(); B.pub.close(); B.pri.close()
        B2 = Season('/tmp/t_resume_b', 2027, seed=9, create=False); self.assertEqual(B2.date, datetime.date(2028, 1, 11)); B2.run()
        sa = [tuple(r) for r in A.pub.execute('select id,date,home,away,hs,as_ from sched order by id')]; sb = [tuple(r) for r in B2.pub.execute('select id,date,home,away,hs,as_ from sched order by id')]
        self.assertEqual(sa, sb)

class Tiebreakers(unittest.TestCase):
    conf = {t: 'East' for t in 'BOS BKN NYK PHI TOR CHI CLE DET IND MIL ATL CHA MIA ORL WAS'.split()}
    def g(self, *specs): return [dict(home=h, away=a, hs=hs, as_=as_) for h, a, hs, as_ in specs]
    def test_head_to_head_breaks_two_team_tie(self):
        games = self.g(('NYK', 'BOS', 100, 95), ('BOS', 'NYK', 90, 99), ('CLE', 'NYK', 100, 90), ('NYK', 'CLE', 90, 100), ('BOS', 'CLE', 100, 90), ('CLE', 'BOS', 90, 100))
        r, h = records(games, self.conf); self.assertEqual((r['NYK']['w'], r['BOS']['w']), (2, 2)); order = rank_conference(list(self.conf), r, h, self.conf)
        self.assertLess(order.index('NYK'), order.index('BOS'))
    def test_division_winner_beats_non_winner_when_h2h_even(self):
        games = self.g(('MIA', 'WAS', 100, 90), ('WAS', 'MIA', 90, 100), ('MIA', 'ORL', 100, 90), ('NYK', 'BOS', 100, 90), ('BOS', 'NYK', 90, 100), ('ATL', 'CHA', 100, 90), ('CHA', 'ATL', 90, 100), ('PHI', 'TOR', 100, 90))
        r, h = records(games, self.conf)                                   # NYK and ATL are both 2-0 with no head-to-head: NYK wins its division, ATL does not (MIA is 3-0)
        for salt in 'abcdef': self.assertLess(rank_conference(list(self.conf), r, h, self.conf, salt=salt).index('NYK'), rank_conference(list(self.conf), r, h, self.conf, salt=salt).index('ATL'))
    def test_point_differential_last_resort_then_stable(self):
        games = self.g(('CLE', 'MIA', 110, 90), ('IND', 'ORL', 101, 100)); r, h = records(games, self.conf)
        a = rank_conference(list(self.conf), r, h, self.conf, salt='s'); b = rank_conference(list(self.conf), r, h, self.conf, salt='s'); self.assertEqual(a, b); self.assertLess(a.index('CLE'), a.index('IND'))
if __name__ == '__main__': unittest.main()
