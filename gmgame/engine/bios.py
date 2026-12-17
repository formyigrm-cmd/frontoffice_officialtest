"""Player bios (age, height, weight, experience) and hidden personality/potential. Generated deterministically from an RNG."""
import datetime, math
SEASON_START = datetime.date(2027, 10, 1)          # ages are measured at the start of the next season
AGE_W = {19: .5, 20: 1.8, 21: 3, 22: 4, 23: 5.5, 24: 6.5, 25: 7, 26: 7, 27: 6.5, 28: 6, 29: 5.2, 30: 4.5, 31: 3.6, 32: 2.8, 33: 2.0, 34: 1.4, 35: .9, 36: .5, 37: .25, 38: .1}
HT = {'PG': (74.5, 1.8), 'SG': (77.0, 1.8), 'G': (76.0, 2.0), 'SF': (79.0, 1.7), 'F': (80.0, 1.8), 'PF': (81.0, 1.7), 'C': (83.5, 1.8)}
TRAITS = ('selfish', 'winner', 'money', 'loyal', 'competitive', 'quiet', 'drama')

def pick_age(rng, ovr):
    w = dict(AGE_W)
    for a in w:
        if ovr >= 85: w[a] *= 2.2 if 24 <= a <= 31 else 0.25 if a <= 21 or a >= 35 else 1.0
        elif ovr >= 72: w[a] *= 1.4 if 23 <= a <= 31 else 0.7
        elif ovr < 55: w[a] *= 1.5 if a <= 22 or a >= 31 else 0.8
    ages = list(w); return rng.choices(ages, weights=[w[a] for a in ages])[0]

def make_bio(rng, pos, ovr, age=None, ref=SEASON_START):
    age = age or pick_age(rng, ovr); mu, sd = HT[pos]; ht = int(round(rng.gauss(mu, sd)))
    wt = int(round(165 + (ht - 72) * 7.3 + rng.gauss(0, 9) + (8 if pos in ('C', 'PF') else 0)))
    lo = ref - datetime.timedelta(days=int((age + 1) * 365.25) - 1); hi = ref - datetime.timedelta(days=int(age * 365.25))
    born = lo + datetime.timedelta(days=rng.randint(0, max(0, (hi - lo).days)))
    exp = max(0, min(age - 19, int(round(age - 20 + rng.gauss(0, 0.8)))))
    if age <= 19: exp = 0
    return dict(born=born.isoformat(), ht=ht, wt=wt, exp=exp, age=age)

def age_at(born, on):
    b = datetime.date.fromisoformat(born); return on.year - b.year - ((on.month, on.day) < (b.month, b.day))

def make_pot(rng, ovr, age):
    if age >= 27: return ovr
    room = max(0.0, rng.gauss((27 - age) * 1.15, 3.2)) * (1.0 if ovr < 85 else 0.5)
    return min(99, int(round(ovr + room)))

def make_traits(rng):
    t = {k: round(rng.betavariate(2, 3), 2) for k in TRAITS}
    return t
