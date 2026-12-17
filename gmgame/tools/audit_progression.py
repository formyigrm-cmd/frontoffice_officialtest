"""Multi-season stability audit: sims full seasons, then rolls the offseason (progression, retirements, draft). python tools/audit_progression.py saves/dev N"""
import sys, os, shutil, random, sqlite3, statistics as st, collections, datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from engine.league import load, run_season, make_schedule
from engine import offseason
from engine.bios import age_at

def snapshot(save, year):
    pub = sqlite3.connect(save + '/public.db'); pri = sqlite3.connect(save + '/private.db')
    ovr = dict(pri.execute('select player_id, ovr from ratings')); start = datetime.date(year, 10, 1)
    rows = [(pid, pos, age_at(born, start), ovr[pid], st_) for pid, pos, born, st_ in pub.execute("select id,pos,born,status from players where team not in ('RET','FA')")]
    top = sorted(rows, key=lambda r: -r[3]); return dict(n=len(rows), age=st.mean(r[2] for r in rows), top10=st.mean(r[3] for r in top[:10]), top50=st.mean(r[3] for r in top[:50]), n85=sum(r[3] >= 85 for r in rows), n90=sum(r[3] >= 90 for r in rows),
        mean=st.mean(r[3] for r in rows), young=sum(r[2] <= 22 for r in rows), old=sum(r[2] >= 33 for r in rows), oldest=max(r[2] for r in rows))

def main(src, years, work='/tmp/prog_audit'):
    if os.path.exists(work): shutil.rmtree(work)
    shutil.copytree(src, work); rng = random.Random(2024); hist = []; ret_ages = []; gen = 0; fake = 0; guards_conv = 0
    for y in range(years):
        year = 2027 + y; teams, meta, base = load(work); tot, ttot = run_season(teams, meta, seed=300 + y)
        offseason.record_season(work, f'{2026+y}-{str(27+y)}', tot, ttot, meta)
        standings = {a: (t['w'], t['g'] - t['w']) for a, t in ttot.items()}
        s = offseason.roll(work, year, standings, rng); ret_ages += [r[1] for r in s['retired']]
        gen += s['class_flags']['generational']; fake += s['class_flags']['fake_hype']
        snap = snapshot(work, year); hist.append(snap)
        print(f"yr {y+1:2d}: players {snap['n']} age {snap['age']:.1f} top10 {snap['top10']:.1f} top50 {snap['top50']:.1f} mean {snap['mean']:.1f} #85+ {snap['n85']} #90+ {snap['n90']} age<=22 {snap['young']} age>=33 {snap['old']} oldest {snap['oldest']} | retired {len(s['retired'])} (avg age {st.mean([r[1] for r in s['retired']] or [0]):.1f}) left {len(s['left'])} | #1 pick {s['draft'][0][2]} pot {s['draft'][0][6]} ({s['draft'][0][7]})")
    print(f"\nclasses with a truly generational prospect: {gen}/{years}; classes with a hyped non-generational: {fake}/{years}")
    return hist

if __name__ == '__main__': main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 10)
