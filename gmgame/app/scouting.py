"""Qualitative scouting notes derived ONLY from public per-game stats (never from hidden ratings)."""
def notes(s):
    """s: dict-like row of season_stats. Returns a short list of plain-language notes."""
    out = []
    if s['gp'] is None or not s['mpg']: return ['No NBA game film yet. Scouts only have workout and league reports.']
    pts, reb, ast, stl, blk, tov, ts, usg, tp = (s[k] or 0 for k in ('pts', 'reb', 'ast', 'stl', 'blk', 'tov', 'ts', 'usg', 'tp'))
    if pts >= 27: out.append('Lead scorer who can get a bucket whenever the offense stalls.')
    elif pts >= 20: out.append('Reliable second option who scores at volume.')
    elif pts >= 13 and usg < 22: out.append('Low-maintenance scorer who lives off the flow of the offense.')
    if ts >= 64 and pts >= 12: out.append('Very efficient. Rarely wastes a possession.')
    elif ts and ts < 55 and usg >= 24: out.append('Heavy shot diet with shaky efficiency; streaky on bad nights.')
    if ast >= 9: out.append('Elite table-setter who sees passing lanes early.')
    elif ast >= 6: out.append('Plus playmaker for his position.')
    if tov >= 4 and ast >= 5: out.append('Loose with the ball at times. Turnovers come with the creation.')
    if reb >= 12: out.append('Dominant on the glass.')
    elif reb >= 8: out.append('Strong rebounder who finishes possessions.')
    if blk >= 2: out.append('Rim protector who changes shots without fouling.')
    if stl >= 2: out.append('Disruptive hands; plays the passing lanes.')
    if tp >= 41 and pts >= 10: out.append('Dangerous from deep and stretches the floor.')
    if s['mpg'] < 12 and not out: out.append('End-of-rotation piece; limited sample.')
    return out[:4] or ['Steady role player. Does the little things.']
