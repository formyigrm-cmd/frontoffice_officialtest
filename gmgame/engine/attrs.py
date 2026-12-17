"""Derive hidden per-player simulation tendencies from a baseline stat line (+ position, hidden overall).
All of this is PRIVATE: it never reaches the app. Units: weights are per-play / per-minute rates."""
import math, hashlib

GUARD, BIG = {'PG', 'SG', 'G'}, {'C', 'PF'}
def _h(pid, salt):  # stable pseudo-random in [0,1) per player
    return int(hashlib.md5(f'{pid}:{salt}'.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
clip = lambda x, a, b: max(a, min(b, x))

def derive(pid, pos, ovr, b, pace=100.0):
    """b: baseline dict (gp,mpg,pts,reb,ast,stl,blk,tov,fg,tp,ft,ts,usg,ortg,drtg) or None for generated depth players."""
    big, guard = pos in BIG, pos in GUARD
    if b:
        b = dict(b)
        for k, dv in (('fg', 45.0), ('tp', 0.0), ('ft', 70.0), ('ts', 52.0), ('usg', 15.0), ('tov', 1.0), ('stl', 0.5), ('blk', 0.3), ('ast', 1.0), ('reb', 2.0), ('pts', 4.0), ('drtg', None), ('ortg', None)):
            if b.get(k) is None: b[k] = dv
    if b is None or not b.get('mpg'):
        q = (ovr - 40) / 60.0
        return dict(pid=pid, pos=pos, ovr=ovr, target_min=0.0, u=15 + 4 * q, tov_r=0.15, p_fga=0.80, p_trip=0.06, p3_share=0.12 if big else 0.38, p2=0.45 + 0.05 * q, p3=0.30 + 0.04 * q,
                    ftp=0.70 + 0.05 * q, orb_w=0.10 if big else 0.03, drb_w=0.17 if big else 0.08, ast_w=0.03 if big else 0.07, stl_w=0.012, blk_w=0.03 if big else 0.008,
                    pf_w=0.095, def_imp=-0.7 + 1.0 * q, stamina=0.9 + 0.2 * _h(pid, 's'), iq=0.4, scoring_guard=False)
    mpg = b['mpg']; pts = b['pts']; ts = max(40.0, b['ts']) / 100
    S = pts / (2 * ts)                                   # FGA + 0.44*FTA per game (from points and true shooting)
    ftr = clip(0.17 + 0.005 * pts + (0.05 if big else 0) + 0.04 * (_h(pid, 'f') - 0.5), 0.15, 0.55)
    fga = S / (1 + 0.44 * ftr); fta = ftr * fga
    fgp, tpp, ftp = b['fg'] / 100, b['tp'] / 100, b['ft'] / 100
    fgm = fgp * fga; ftm = ftp * fta
    tpm = pts - 2 * fgm - ftm
    share_default = 0.10 if pos == 'C' else 0.28 if pos == 'PF' else 0.38 if pos in ('SF', 'F') else 0.48
    if tpp > 0.05 and tpm > 0.1: tpa = tpm / tpp; share = clip(tpa / fga, 0.03, 0.70)
    else: share = share_default * (0.5 if tpp < 0.05 else 1)
    tpa = share * fga; tpm_f = min(tpp * tpa, fgm * 0.95)
    p2 = clip((fgm - tpm_f) / max(0.5, fga - tpa), 0.36, 0.74); p3 = clip(tpp if tpp > 0.05 else 0.30, 0.22, 0.47)
    plays = fga + 0.44 * fta + b['tov']
    d = dict(pid=pid, pos=pos, ovr=ovr, target_min=mpg, u=max(5.0, b['usg']), tov_r=clip(b['tov'] / plays, 0.04, 0.30), p_fga=fga / plays, p_trip=0.44 * fta / plays,
             p3_share=share, p2=p2, p3=p3, ftp=clip(ftp, 0.4, 0.95), ftr=ftr)
    ofrac = 0.30 if big else 0.18 if pos in ('SF', 'F') else 0.10
    rpm = b['reb'] / mpg
    d.update(orb_w=rpm * ofrac, drb_w=rpm * (1 - ofrac), ast_w=b['ast'] / mpg, stl_w=b['stl'] / mpg, blk_w=b['blk'] / mpg,
             pf_w=(0.095 if big else 0.080) * (0.8 + 0.4 * _h(pid, 'p')), stamina=0.85 + 0.3 * _h(pid, 's'))
    d['def_imp'] = 0.0; d['_drtg'] = b.get('drtg'); d['_stlblk'] = (b['stl'] + b['blk']) / mpg
    d['scoring_guard'] = bool(guard and b['pts'] >= 1.9 * max(b['ast'], 0.5) and b['usg'] >= 21)
    return d

def finish_def_imp(plist):
    """Defensive impact z-score: blend of DRtg (lower better), overall, steals/blocks. Needs the league-wide list."""
    def z(vals):
        m = sum(vals) / len(vals); sd = (sum((v - m) ** 2 for v in vals) / len(vals)) ** 0.5 or 1; return m, sd
    dr = [p['_drtg'] for p in plist if p.get('_drtg')]; md, sd_d = z(dr)
    ov = [p['ovr'] for p in plist]; mo, sd_o = z(ov)
    sb = [p['_stlblk'] for p in plist if '_stlblk' in p]; ms, sd_s = z(sb)
    for p in plist:
        if '_drtg' not in p: continue
        zd = -(p['_drtg'] - md) / sd_d if p['_drtg'] else 0.0
        p['def_imp'] = clip(0.45 * zd + 0.30 * (p['ovr'] - mo) / sd_o + 0.25 * (p['_stlblk'] - ms) / sd_s, -2.5, 2.5)


def synthetic_baseline(pos, ovr, rng, mpg=None):
    """Plausible per-game line for a player of a given hidden overall, used for rookies and generated players (never shown directly)."""
    big, guard = pos in BIG, pos in GUARD
    q = (ovr - 40) / 60.0
    mpg = mpg if mpg is not None else clip(2 + (ovr - 45) * 0.78, 0, 36)
    pts36 = 7 + 24 * q * q + 5 * q + rng.gauss(0, 1.5); usg = clip(15 + 17 * q + rng.gauss(0, 1.5), 12, 33)
    pts = clip(pts36 * mpg / 36, 0, 33); ts = clip(51 + 13 * q + rng.gauss(0, 1.8), 46, 67)
    reb36 = (10.5 if big else 6.2 if pos in ('SF', 'F') else 4.0) * (0.7 + 0.6 * q) + rng.gauss(0, 0.8)
    ast36 = (3.0 if big else 5.0 if pos in ('SF', 'F') else 7.5) * (0.6 + 0.8 * q) + rng.gauss(0, 0.8) if not (guard and rng.random() < 0.45) else 3.5 * (0.6 + 0.8 * q)
    return dict(gp=82, mpg=mpg, pts=pts, reb=max(0.2, reb36 * mpg / 36), ast=max(0.1, ast36 * mpg / 36), stl=max(0.1, (1.2 + 0.6 * q) * mpg / 36), blk=max(0.0, ((1.6 if big else 0.5) * (0.5 + q)) * mpg / 36),
                tov=max(0.2, (1.6 + 1.8 * q) * mpg / 36 * (1.0 if guard else 0.8)), fg=clip(41 + 9 * q + (5 if big else 0) + rng.gauss(0, 1.5), 38, 62), tp=0.0 if (big and rng.random() < 0.6) else clip(30 + 8 * q + rng.gauss(0, 2), 25, 43),
                ft=clip(66 + 14 * q + (-6 if big else 3) + rng.gauss(0, 3), 50, 92), ts=ts, usg=usg, ortg=None, drtg=None)
