"""Run N full seasons end to end (schedule, Cup, Play-In, playoffs, awards-lite, offseason roll). python tools/run_seasons.py saves/dev N [work_dir]"""
import sys, os, shutil, time, random, collections
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from engine.season import Season
from engine import offseason, market, owner, finance

def run(src, n, work='/tmp/run_seasons', seed=11, verbose=True):
    if os.path.exists(work): shutil.rmtree(work)
    shutil.copytree(src, work); rng = random.Random(seed); out = []
    for i in range(n):
        year = 2027 + i; t0 = time.time(); S = Season(work, year, seed=seed + i); S.run(); tot, ttot = S.totals()
        po = collections.Counter()
        for r in S.pub.execute("select hi, lo, hi_w, lo_w from series where season=?", (S.label,)): po[r['hi']] += r['hi_w']; po[r['lo']] += r['lo_w']
        playoff = {t for r in S.pub.execute("select hi, lo from series where season=?", (S.label,)) for t in r}
        offseason.record_season(work, S.label, tot, ttot, S.meta)
        standings = {a: (t['w'], t['g'] - t['w']) for a, t in ttot.items()}
        champ = S.pub.execute("select text from history where season=? and kind='champion'", (S.label,)).fetchone()[0]
        fin = S.pub.execute("select hi,lo,hi_w,lo_w from series where season=? and id='F41'", (S.label,)).fetchone()
        top = sorted(standings.items(), key=lambda x: -x[1][0])[:3]; cup = S.pub.execute("select text from events where season=? and kind='cup' order by id desc limit 1", (S.label,)).fetchone()
        home = collections.Counter(r['home'] for r in S.pub.execute("select home from sched where season=? and kind in ('playoff','playin')", (S.label,)))
        fin_t = owner.season_finances(S.pub, S.label, year, ttot, home); S.pub.commit()
        summ = offseason.roll(work, year + 1, standings, rng, playoff_teams=playoff, po_wins=po, market=market.offseason_moves)
        out.append(dict(label=S.label, champ=champ, finals=tuple(fin), top=top, secs=time.time() - t0, draft1=summ['draft'][0], retired=len(summ['retired'])))
        if verbose: print(f"{S.label}: champion {champ} (Finals {fin['hi']} {fin['hi_w']}-{fin['lo_w']} {fin['lo']}) | best records {[(a, w) for a, (w, l) in top]} | {cup[0] if cup else ''} | #1 pick {summ['draft'][0][2]} ({summ['draft'][0][1]}) | {time.time()-t0:.1f}s")
        S.pub.commit(); S.pub.close(); S.pri.close()
    return out
if __name__ == '__main__': run(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3, *(sys.argv[3:4]))
