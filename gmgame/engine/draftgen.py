"""Draft class generation, lottery with real NBA odds, and prospect college lines. Hidden truth (pot/ovr_now) is separate from visible hype/production."""
import math, random, datetime
from .names import make_name
from .bios import make_bio, make_traits
from .attrs import clip

SCHOOLS = ["Lakeshore Tech", "Cascade State", "Redwood University", "Granite Valley", "Coastal Carolina Tech", "Midland A&M", "Bayou State", "Summit University", "Prairie State", "Harborview College", "Ironwood University", "Delta Tech", "Alder Ridge", "Eastern Plains", "Northgate University", "Sunbelt State", "Blue Mesa", "Pinecrest University", "Riverton State", "Highland Tech", "Magnolia State", "Capital City University", "Silver Lake", "Mountain West Tech", "Orchard Hills", "Crescent University", "Frontier State", "Tidewater Tech", "Aspen Ridge", "Lone Star Christian"]
POS = ['PG', 'SG', 'SF', 'PF', 'C']; POS_W = [17, 19, 21, 20, 15]
LOTTERY_COMBOS = [140, 140, 140, 125, 105, 90, 75, 60, 45, 30, 20, 15, 10, 5]

def lottery(rng, worst_first):
    """worst_first: the 14 non-playoff teams ordered worst -> best. Returns the order of picks 1-14 using the real combination odds (top four drawn)."""
    pool = list(zip(worst_first, LOTTERY_COMBOS)); top = []
    for _ in range(4):
        tot = sum(w for _, w in pool); r = rng.random() * tot; acc = 0
        for i, (t, w) in enumerate(pool):
            acc += w
            if r < acc: top.append(t); pool.pop(i); break
    return top + [t for t, _ in pool]                      # remaining teams slot in by record

def college_line(rng, ovr_now, age, pos, inflate=1.0):
    big = pos in ('PF', 'C'); q = (ovr_now - 35) / 40.0
    mpg = clip(rng.gauss(29 + 6 * q, 3), 18, 37); usg = clip(21 + 8 * q + rng.gauss(0, 2) + (4 if inflate > 1 else 0), 17, 36)
    pts = clip((9 + 17 * q) * inflate + rng.gauss(0, 1.6), 5, 31); ts = clip(53 + 8 * q - (5 if inflate > 1 else 0) + rng.gauss(0, 2.2) + (1.5 if age >= 22 else 0), 46, 69)
    return dict(gp=int(rng.randint(28, 36)), mpg=round(mpg, 1), pts=round(pts, 1), reb=round(clip((6 if big else 3.2) * (0.7 + 0.7 * q) * inflate + rng.gauss(0, .7), 1, 14), 1),
                ast=round(clip((1.6 if big else 3.8) * (0.7 + 0.7 * q) + rng.gauss(0, .6), .3, 9), 1), stl=round(clip(1.1 + 0.6 * q + rng.gauss(0, .3), .3, 2.6), 1), blk=round(clip((1.6 if big else 0.4) * (0.6 + q) + rng.gauss(0, .3), 0, 4), 1),
                fg=round(clip(44 + 7 * q + (5 if big else 0), 38, 64) + rng.gauss(0, 1.5), 1), tp=round(clip(31 + 6 * q + rng.gauss(0, 3), 24, 44), 1), ft=round(clip(68 + 10 * q + rng.gauss(0, 4), 50, 92), 1), ts=round(ts, 1), usg=round(usg, 1))

def generate_class(rng, year, taken, n=100):
    cq = rng.gauss(0, 1.0); gen_flag = rng.random() < 0.025; fake_flag = rng.random() < 0.22
    pots = [49 + 30 * math.exp(-i / 40.0) + 9 * math.exp(-i / 5.0) + rng.gauss(0, 2.8) + 2.0 * cq * math.exp(-i / 30.0) for i in range(n)]
    pots.sort(reverse=True)
    if gen_flag: pots[0] = rng.uniform(96, 99)
    out = []
    for i, pot in enumerate(pots):
        age = rng.choices([19, 20, 21, 22, 23], weights=[34, 26, 18, 15, 7])[0]; pos = rng.choices(POS, weights=POS_W)[0]
        growth = clip(rng.gauss(17 - 0.12 * (pot - 60) + (2.5 if age == 19 else 1.2 if age == 20 else -1.5 if age == 22 else -3 if age >= 23 else 0), 3.0), 2, 30)
        ovr_now = int(clip(pot - growth, 33, 80)); pot = int(round(pot)); name = make_name(rng, taken); taken.add(name)
        inflate = 1.0
        if fake_flag and i == 3 and not gen_flag: inflate = 1.38                       # a hyped, inflated-production prospect who is not actually generational
        bio = make_bio(rng, pos, ovr_now, age=age, ref=datetime.date(year, 10, 1))
        line = college_line(rng, ovr_now, age, pos, inflate)
        hype = 'generational' if (i == 0 and gen_flag) or (inflate > 1) else 'elite' if pot >= 80 else 'lottery' if i < 14 else 'first-round' if i < 30 else 'second-round' if i < 60 else 'long-shot'
        out.append(dict(name=name, pos=pos, age=age, ovr_now=ovr_now, pot=pot, school=rng.choice(SCHOOLS), college=line, hype=hype, truth_generational=bool(i == 0 and gen_flag), **{k: v for k, v in bio.items() if k != 'age'}))
    # draft value sorts by a blend of truth and noisy visible production (teams are imperfect)
    for p in out: p['value'] = 0.62 * p['pot'] + 0.38 * p['ovr_now'] + rng.gauss(0, 3.0) + (3.5 if p['hype'] == 'generational' else 0)
    out.sort(key=lambda p: -p['value']); return out, dict(generational=gen_flag, fake_hype=fake_flag)
