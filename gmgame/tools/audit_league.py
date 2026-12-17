import sys, re, collections, json
sys.path.insert(0, 'tools')
from parse_league import parse
d = parse(sys.argv[1])
ABBR = {v['team']: k for k, v in d['rosters'].items()}
print('teams', len(d['standings']), 'rosters', len(d['rosters']))
# roster sizes
sizes = {k: len(v['players']) for k, v in d['rosters'].items()}
print('roster size min/max', min(sizes.values()), max(sizes.values()), sorted(sizes.items(), key=lambda x: x[1])[:5])
print('unparsed roster entries', sum(1 for v in d['rosters'].values() for p in v['players'] if 'unparsed' in p))
# games: dates & team game counts
gc = collections.Counter(); wins = collections.Counter(); dates = [g['date'] for g in d['games']]
for g in d['games']:
    gc[g['home']] += 1; gc[g['away']] += 1
    if g['hsc'] > g['asc']: wins[g['home']] += 1
    else: wins[g['away']] += 1
print('games', len(d['games']), 'first', dates[0], 'last', dates[-1])
print('team game counts min/max', min(gc.values()), max(gc.values()))
over = {t: c for t, c in gc.items() if c > 82}
print('teams with >82 games (playoffs included?)', len(over))
# standings vs games (first 82 per team in file order)
seen = collections.Counter(); W = collections.Counter(); reg = 0
for g in d['games']:
    if seen[g['home']] >= 82 or seen[g['away']] >= 82: continue
    seen[g['home']] += 1; seen[g['away']] += 1; reg += 1
    W[g['home'] if g['hsc'] > g['asc'] else g['away']] += 1
print('regular-season games (first-82 cutoff)', reg)
mism = [(t, W[t], d['standings'][n]['W']) for n, v in d['standings'].items() for t in [ABBR[n]] if W[t] != v['W']]
print('standings W mismatches vs box-score games:', len(mism), mism[:8])
# players table vs roster
pl = {(p['name'], p['team']) for p in d['players']}
ros = {(p['name'], k) for k, v in d['rosters'].items() for p in v['players']}
print('players in stats table', len(pl), 'on rosters', len(ros))
print('on roster but no stats row', len(ros - pl), sorted(ros - pl)[:6])
print('stats row but not on that roster', len(pl - ros), sorted(pl - ros)[:10])
# duplicates names
nc = collections.Counter(p['name'] for p in d['players']); print('duplicate names', [n for n, c in nc.items() if c > 1])
# BJ
print([p for p in d['players'] if p['name'] == 'BJ Island'])
print([ (k,p) for k,v in d['rosters'].items() for p in v['players'] if p['name']=='BJ Island'])
# box-score points check
bad = 0
for g in d['games'][:400]:
    for tm, sc in ((g['away'], g['asc']), (g['home'], g['hsc'])):
        pts = sum(int(x) for x in re.findall(r'(\d+) pts', g['box'][tm]))
        if pts != sc: bad += 1
print('box pts != team score (first 400 games, team-sides):', bad, 'of 800')
# box lines truncated?
print('sample box line len max', max(len(v) for g in d['games'][:50] for v in g['box'].values()))
# transactions: unresolved players
print('trade log entries', len(d['transactions']))
