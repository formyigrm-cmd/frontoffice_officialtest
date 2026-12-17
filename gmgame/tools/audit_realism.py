"""Realism audit: simulate seasons with the calibrated engine and compare league norms. Usage: python tools/audit_realism.py saves/dev [seasons]"""
import sys, os, random, collections, statistics as st
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from engine.league import load, run_season, make_schedule
from engine.sim import simulate

def main(save, seasons=3):
    teams, meta, base = load(save); rows = []
    tw = {a: m['w'] for a, m in meta.items()}
    corr_all = []; mae_all = []; order_hits = collections.Counter(); champs = collections.Counter()
    for sidx in range(seasons):
        games = make_schedule(meta, random.Random(50 + sidx)); rng = random.Random(900 + sidx)
        tot = collections.defaultdict(collections.Counter); ttot = collections.defaultdict(collections.Counter)
        margins = []; resid = []; home_w = 0; ots = 0; fifty = 0; td = 0; hi = 0; lo = 999; close = 0; blow = 0; upsets = 0; fav_games = 0; scorers = []
        tstr = {a: m['mov'] for a, m in meta.items()}
        for h, a in games:
            b = simulate(teams[h], teams[a], rng); sa, sh = b['score']; margins.append(sh - sa); resid.append(sh - sa - (meta[h]['mov'] - meta[a]['mov'] + 2.5)); home_w += sh > sa; ots += b['ot'] > 0
            close += abs(sh - sa) <= 5; blow += abs(sh - sa) >= 20
            fav = h if tstr[h] + 1.5 > tstr[a] else a; fav_games += abs(tstr[h] + 1.5 - tstr[a]) >= 4; win = h if sh > sa else a
            if abs(tstr[h] + 1.5 - tstr[a]) >= 4: upsets += win != fav
            for ab, own, opp, rws in ((a, sa, sh, b['teams'][0]), (h, sh, sa, b['teams'][1])):
                tc = ttot[ab]; tc['g'] += 1; tc['w'] += own > opp; tc['pf'] += own; tc['pa'] += opp
                for r in rws:
                    if r['pts'] >= 50: fifty += 1
                    dd = sum(1 for k in ('pts', 'reb', 'ast', 'stl', 'blk') if r[k] >= 10); td += dd >= 3
                    pc = tot[r['pid']]; pc['gp'] += 1; pc['pts'] += r['pts']; pc['min'] += r['min']
                    scorers.append(r['pts'])
        wins = {a: ttot[a]['w'] for a in teams}; ta = [tw[a] for a in teams]; sa_ = [wins[a] for a in teams]
        mean_t = st.mean(ta); mean_s = st.mean(sa_)
        corr = sum((x - mean_t) * (y - mean_s) for x, y in zip(ta, sa_)) / (len(ta) * st.pstdev(ta) * st.pstdev(sa_)); corr_all.append(corr)
        mae = st.mean(abs(x - y) for x, y in zip(ta, sa_)); mae_all.append(mae)
        east = [a for a, m in sorted(meta.items(), key=lambda x: -wins[x[0]]) if m['conf'] == 'East'][:6]; west = [a for a, m in sorted(meta.items(), key=lambda x: -wins[x[0]]) if m['conf'] == 'West'][:6]
        print(f"season {sidx+1}: E {[(a, wins[a]) for a in east]}  W {[(a, wins[a]) for a in west]}")
        rows.append(dict(resid_sd=st.pstdev(resid), margin_sd=st.pstdev(margins), home=home_w / len(games), ot=ots / len(games), fifty=fifty, td=td, close=close / len(games), blow=blow / len(games), upset=upsets / max(1, fav_games), ppg=st.mean(ttot[a]['pf'] / ttot[a]['g'] for a in teams), wmin=min(wins.values()), wmax=max(wins.values()), wsd=st.pstdev(sa_)))
    avg = lambda k: st.mean(r[k] for r in rows)
    print(f"\nWINS vs target: corr {st.mean(corr_all):.2f}, MAE {st.mean(mae_all):.1f} wins | win range {avg('wmin'):.0f}-{avg('wmax'):.0f}, SD {avg('wsd'):.1f} (NBA ~11-12)")
    print(f"residual margin SD {avg('resid_sd'):.1f} (NBA vs spread ~12) | raw margin SD {avg('margin_sd'):.1f} (file league is more spread out than NBA) | home win% {avg('home'):.3f} (NBA ~.57-.60) | OT games {avg('ot')*100:.1f}% (NBA ~5-6%) | decided by <=5: {avg('close')*100:.0f}% (NBA ~26%) | by 20+: {avg('blow')*100:.0f}% (NBA ~9-10%)")
    print(f"upset rate when favored by 4+ pts {avg('upset')*100:.0f}% (NBA ~25-30%) | 50-pt games/season {avg('fifty'):.1f} (NBA 5-15) | triple-doubles/season {avg('td'):.0f} (NBA ~100-150) | team ppg {avg('ppg'):.1f}")

if __name__ == '__main__': main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3)
