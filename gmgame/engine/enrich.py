"""Add bios (public) and hidden potential/personality/derived attributes (private) to an existing save. Idempotent. python -m engine.enrich saves/dev"""
import os, sys, json, sqlite3, random
from .bios import make_bio, make_pot, make_traits
from .attrs import derive, finish_def_imp

def enrich(save, seed=77):
    rng = random.Random(seed); pub = sqlite3.connect(os.path.join(save, 'public.db')); pri = sqlite3.connect(os.path.join(save, 'private.db'))
    cols = {r[1] for r in pub.execute('pragma table_info(players)')}
    for c, t in (('born', 'TEXT'), ('ht', 'INTEGER'), ('wt', 'INTEGER'), ('exp', 'INTEGER')):
        if c not in cols: pub.execute(f'ALTER TABLE players ADD COLUMN {c} {t}')
    pri.executescript("CREATE TABLE IF NOT EXISTS potential(player_id TEXT PRIMARY KEY, pot INTEGER); CREATE TABLE IF NOT EXISTS personality(player_id TEXT, k TEXT, v REAL); CREATE TABLE IF NOT EXISTS player_attrs(player_id TEXT PRIMARY KEY, attrs TEXT);")
    ovr = dict(pri.execute('select player_id, ovr from ratings')); base = {pid: json.loads(j) for pid, j in pri.execute('select player_id, stats_json from baseline')}
    pace = dict((a, p) for a, p in pub.execute('select abbr,pace from teams'))
    rows = pub.execute('select id,name,pos,team from players where born is null').fetchall(); attrs = {}
    for pid, name, pos, team in rows:
        bio = make_bio(rng, pos, ovr[pid]); pub.execute('UPDATE players SET born=?, ht=?, wt=?, exp=? WHERE id=?', (bio['born'], bio['ht'], bio['wt'], bio['exp'], pid))
        pri.execute('INSERT OR REPLACE INTO potential VALUES(?,?)', (pid, make_pot(rng, ovr[pid], bio['age'])))
        for k, v in make_traits(rng).items(): pri.execute('INSERT INTO personality VALUES(?,?,?)', (pid, k, v))
    have = {r[0] for r in pri.execute('select player_id from player_attrs')}
    allp = pub.execute('select id,name,pos,team from players').fetchall(); lst = []
    for pid, name, pos, team in allp:
        if pid in have: continue
        a = derive(pid, pos, ovr[pid], base.get(pid), pace.get(team, 100.0)); a['name'] = name; a['team'] = team; attrs[pid] = a; lst.append(a)
    if lst: finish_def_imp(lst)
    for a in lst:
        pri.execute('INSERT OR REPLACE INTO player_attrs VALUES(?,?)', (a['pid'], json.dumps({k: v for k, v in a.items() if k not in ('name', 'team')})))
    pub.commit(); pri.commit()
    from . import finance
    if not pub.execute("select 1 from sqlite_master where name='contracts'").fetchone() or pub.execute('select count(*) from contracts').fetchone()[0] == 0: finance.generate_contracts(save, 2027, random.Random(seed + 1))
    return len(rows), len(lst)

if __name__ == '__main__': print(enrich(sys.argv[1]))
