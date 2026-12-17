"""Reference apps over PUBLIC data: Chatter (social), Courtside (scores/news), Hoopsheet (reference stats), Statline (ask), Pulse (mobile alerts)."""
import json, zlib, datetime, collections
from flask import render_template, request, abort, redirect, url_for
from .store import public
from pubstats import advstats, pbp
from pubstats.statline import Statline

_cache = {}
def season_label(db):
    r = db.execute('select max(season) from sched').fetchone() if db.execute("select 1 from sqlite_master where name='sched'").fetchone() else None
    return (r[0] if r and r[0] else None) or db.execute("select v from meta where k='season'").fetchone()[0]
def sim_date(db, label):
    r = db.execute('select v from meta where k=?', (f'date:{label}',)).fetchone(); return datetime.date.fromisoformat(json.loads(r[0])) if r else None
def has(db, table): return db.execute("select 1 from sqlite_master where name=?", (table,)).fetchone() is not None
def adv(db, label, phase='reg'):
    last = db.execute("select coalesce(max(id),0) from sched where season=? and status='final'", (label,)).fetchone()[0]; key = (id(db.execute("pragma database_list").fetchall()[0][2]) if False else db.execute("pragma database_list").fetchall()[0][2], label, phase, last)
    if key not in _cache:
        _cache.clear(); _cache[key] = advstats.compute(db, label, phase)
    return _cache[key]
def decode_events(db, gid):
    r = db.execute('select blob from game_events where game_id=?', (gid,)).fetchone(); return json.loads(zlib.decompress(r[0])) if r else None
def linescore(ev):
    qend = {}; last = (0, 0)
    for q, t, kind, ti, pid, pl in ev:
        if kind == 'score': last = pl
        qend[q] = last
    out = []; prev = (0, 0)
    for q in sorted(qend): out.append((qend[q][0] - prev[0], qend[q][1] - prev[1])); prev = qend[q]
    return out
def nick(name): return name.split(' ')[-1] if name != 'Portland Trail Blazers' else 'Trail Blazers'

def register(app):
    @app.template_filter('ts')
    def ts_f(v): return datetime.datetime.fromisoformat(v).strftime('%b %d · %-I:%M %p') if v else ''
    @app.template_filter('shortd')
    def shortd(v): return datetime.date.fromisoformat(v).strftime('%a, %b %-d')
    @app.template_filter('num')
    def num(v): return '–' if v is None else (f'{v/1e6:.1f}M' if v >= 1_000_000 else f'{v/1e3:.1f}K' if v >= 10_000 else f'{v:,}')
    @app.template_filter('f2')
    def f2(v): return '–' if v is None else f'{v:.2f}'
    @app.template_filter('f3')
    def f3(v): return '–' if v is None else f'{v:.3f}'.lstrip('0') if abs(v) < 1 else f'{v:.3f}'

    # ---------------- Chatter (social) ----------------
    @app.route('/social')
    def social():
        db = public(); kind = request.args.get('k', 'all'); team = request.args.get('t'); page = int(request.args.get('p', 0))
        if not has(db, 'posts'): return render_template('apps/empty.html', app='Chatter', msg='No posts yet. Simulate part of a season with the feed switched on.')
        where, args = ['1=1'], []
        if kind != 'all': where.append('a.kind=?'); args.append({'league': 'league', 'analysts': 'analyst', 'beat': 'beat', 'fans': 'fan', 'bots': 'bot', 'insiders': 'insider', 'news': 'news'}.get(kind, kind))
        if team: where.append('(p.team=? OR a.team=?)'); args += [team, team]
        rows = db.execute(f"select p.*, a.handle, a.name, a.kind akind, a.persona, a.verified, a.followers from posts p join accounts a on a.id=p.account_id where {' and '.join(where)} order by p.ts desc, p.id desc limit 60 offset ?", args + [page * 60]).fetchall()
        trend = db.execute("select p.*, a.handle, a.name from posts p join accounts a on a.id=p.account_id order by p.ts desc limit 400").fetchall(); trend = sorted(trend, key=lambda r: -r['likes'])[:5]
        teams = db.execute('select abbr, name from teams order by name').fetchall(); players = {r[0]: r[1] for r in db.execute('select id, name from players')}
        return render_template('apps/social.html', rows=rows, kind=kind, team=team, trend=trend, teams=teams, players=players, page=page)
    @app.route('/social/@<handle>')
    def social_profile(handle):
        db = public(); a = db.execute('select * from accounts where handle=?', (handle,)).fetchone() or abort(404)
        rows = db.execute('select p.*, ? handle, ? name, ? akind, ? persona, ? verified, ? followers from posts p where account_id=? order by ts desc limit 60', (a['handle'], a['name'], a['kind'], a['persona'], a['verified'], a['followers'], a['id'])).fetchall()
        return render_template('apps/profile.html', a=a, rows=rows, players={r[0]: r[1] for r in db.execute('select id, name from players')})

    # ---------------- Courtside ----------------
    @app.route('/courtside')
    def courtside():
        db = public(); label = season_label(db)
        if not has(db, 'sched'): return render_template('apps/empty.html', app='Courtside', msg='No season has been simulated yet.')
        cur = sim_date(db, label); d = request.args.get('d')
        if not d:
            r = db.execute("select max(date) from sched where season=? and status='final'", (label,)).fetchone()[0]; d = r or (cur.isoformat() if cur else '')
        games = db.execute("select * from sched where season=? and date=? order by id", (label, d)).fetchall(); ids = [g['id'] for g in games]
        stars = {}
        if ids:
            q = ','.join('?' * len(ids))
            for r in db.execute(f"select b.game_id, b.pid, b.team, b.pts, b.reb, b.ast from box b where b.game_id in ({q}) order by b.pts+0.7*b.reb+0.9*b.ast desc", ids):
                stars.setdefault(r['game_id'], r)
        teams = {r['abbr']: r['name'] for r in db.execute('select abbr, name from teams')}; names = {r[0]: r[1] for r in db.execute('select id, name from players')}
        dates = [r[0] for r in db.execute("select distinct date from sched where season=? and date<=? order by date", (label, (cur.isoformat() if cur else '9999'))).fetchall()]
        i = dates.index(d) if d in dates else len(dates) - 1
        arts = db.execute("select a.*, ac.name author from articles a left join accounts ac on ac.id=a.author_id where a.kind='recap' order by a.ts desc, a.id desc limit 8").fetchall() if has(db, 'articles') else []
        power = db.execute("select * from articles where kind='power_rankings' order by ts desc limit 1").fetchone() if has(db, 'articles') else None
        inj = db.execute("select i.*, p.name, p.team from injuries i join players p on p.id=i.pid where i.active=1 and i.season=? order by case i.status when 'Out' then 0 else 1 end limit 10", (label,)).fetchall() if has(db, 'injuries') else []
        standings = db.execute('select * from teams order by conf, seed').fetchall()
        return render_template('apps/courtside.html', games=games, d=d, prev=dates[i - 1] if i > 0 else None, nxt=dates[i + 1] if i + 1 < len(dates) else None, stars=stars, teams=teams, names=names, arts=arts, power=power, inj=inj, label=label, standings=standings)
    @app.route('/courtside/game/<int:gid>')
    def game(gid):
        db = public()
        if not has(db, 'sched'): abort(404)
        g = db.execute('select * from sched where id=?', (gid,)).fetchone() or abort(404)
        names = {r[0]: r[1] for r in db.execute('select id, name from players')}; teams = {r['abbr']: r['name'] for r in db.execute('select abbr, name from teams')}
        box = {t: db.execute('select * from box where game_id=? and team=? order by min desc', (gid, t)).fetchall() for t in (g['away'], g['home'])}
        ev = decode_events(db, gid) if has(db, 'game_events') else None; ls = linescore(ev) if ev else []; feed = pbp.simple_pbp(ev, names, (g['away'], g['home']), seed=gid) if ev else []
        moments = db.execute('select * from moments where game_id=?', (gid,)).fetchall() if has(db, 'moments') else []
        dnp = db.execute('select * from dnp where game_id=?', (gid,)).fetchall() if has(db, 'dnp') else []
        allp = request.args.get('all') == '1'; shown = feed if allp else [f for f in feed if f['kind'] in ('fg', 'ft', 'tov', 'period', 'final', 'technical') and (f['kind'] != 'fg' or 'makes' in f['text'] or 'blocked' in f['text'])]
        arts = db.execute('select * from articles where game_id=?', (gid,)).fetchall() if has(db, 'articles') else []
        return render_template('apps/game.html', g=g, box=box, names=names, teams=teams, ls=ls, feed=list(reversed(shown)), moments=moments, dnp=dnp, arts=arts, allp=allp)
    @app.route('/courtside/article/<int:aid>')
    def article(aid):
        db = public(); a = db.execute("select a.*, ac.name author from articles a left join accounts ac on ac.id=a.author_id where a.id=?", (aid,)).fetchone() or abort(404)
        return render_template('apps/article.html', a=a)

    # ---------------- Hoopsheet (reference) ----------------
    @app.route('/ref')
    def ref_home():
        db = public(); label = season_label(db)
        if not has(db, 'box'): return render_template('apps/empty.html', app='Hoopsheet', msg='No box scores yet.')
        rows, lg = adv(db, label); names = {r[0]: r[1] for r in db.execute('select id, name from players')}
        best = sorted([r for r in rows.values() if r['min'] >= 400], key=lambda r: -r['per'])[:15]
        return render_template('apps/ref_home.html', label=label, best=best, names=names, lg=lg)
    @app.route('/ref/leaders')
    def ref_leaders():
        db = public(); label = season_label(db)
        if not has(db, 'box'): return render_template('apps/empty.html', app='Hoopsheet', msg='No box scores yet.')
        rows, lg = adv(db, label); names = {r[0]: r[1] for r in db.execute('select id, name from players')}
        q = [r for r in rows.values() if r['min'] >= 400]; cats = [('PER', 'per', 'f1'), ('True shooting %', 'ts', 'f1'), ('Usage %', 'usg', 'f1'), ('Win Shares', 'ws', 'f1'), ('WS/48', 'ws48', 'f3'), ('BPM (house model)', 'bpm', 'f1'), ('VORP', 'vorp', 'f1'), ('AST %', 'ast_pct', 'f1'), ('TRB %', 'trb_pct', 'f1'), ('On/off (net per 48)', 'on_off', 'f1')]
        boards = [(t, k, f, sorted([r for r in q if r.get(k) is not None], key=lambda r: -r[k])[:10]) for t, k, f in cats]
        return render_template('apps/ref_leaders.html', boards=boards, names=names, label=label)
    @app.route('/ref/player/<pid>')
    def ref_player(pid):
        db = public(); p = db.execute('select * from players where id=?', (pid,)).fetchone() or abort(404); label = season_label(db)
        if not has(db, 'box'): return redirect(url_for('player', pid=pid))
        rows, lg = adv(db, label); me = next((r for r in rows.values() if r['pid'] == pid), None)
        log = db.execute("select b.*, s.date, s.home, s.away, s.hs, s.as_, s.kind, s.id gid from box b join sched s on s.id=b.game_id where b.pid=? and s.season=? order by s.date desc, s.id desc", (pid, label)).fetchall()
        zones = advstats.zones(db, label, pid); cl = advstats.clutch(db, label).get(pid)
        splits = collections.OrderedDict(); 
        for name, cond in (('Home', lambda r: r['home'] == r['team']), ('Away', lambda r: r['away'] == r['team']), ('Wins', lambda r: (r['hs'] > r['as_']) == (r['home'] == r['team'])), ('Losses', lambda r: (r['hs'] > r['as_']) != (r['home'] == r['team']))):
            g = [r for r in log if r['kind'] in ('reg', 'cup_group', 'cup_qf', 'cup_sf', 'playin') and cond(r)]
            if g: splits[name] = dict(gp=len(g), mpg=sum(r['min'] for r in g) / len(g), pts=sum(r['pts'] for r in g) / len(g), reb=sum(r['reb'] for r in g) / len(g), ast=sum(r['ast'] for r in g) / len(g), fg=100 * sum(r['fgm'] for r in g) / max(1, sum(r['fga'] for r in g)))
        career = db.execute('select * from season_stats where player_id=? order by season desc', (pid,)).fetchall(); contract = db.execute("select c.kind, cy.year, cy.salary, cy.status from contracts c join contract_years cy on cy.player_id=c.player_id where c.player_id=? order by cy.year", (pid,)).fetchall() if has(db, 'contracts') else []
        inj = db.execute('select * from injuries where pid=? order by start desc limit 5', (pid,)).fetchall() if has(db, 'injuries') else []
        team = db.execute('select * from teams where abbr=?', (p['team'],)).fetchone()
        return render_template('apps/ref_player.html', p=p, me=me, log=log, zones=zones, cl=cl, splits=splits, career=career, contract=contract, inj=inj, label=label, team=team)
    @app.route('/ref/box/<int:gid>')
    def ref_box(gid):
        db = public()
        if not has(db, 'box'): abort(404)
        g = db.execute('select * from sched where id=?', (gid,)).fetchone() or abort(404); names = {r[0]: r[1] for r in db.execute('select id, name from players')}
        box = {t: db.execute('select * from box where game_id=? and team=? order by min desc', (gid, t)).fetchall() for t in (g['away'], g['home'])}
        def advrow(r, tot):
            fga, fta = r['fga'], r['fta']; ts = 100 * r['pts'] / (2 * (fga + 0.44 * fta)) if (fga + fta) else None; efg = 100 * (r['fgm'] + 0.5 * r['tpm']) / fga if fga else None; usg = 100 * ((fga + 0.44 * fta + r['tov']) * (tot['min'] / 5)) / (r['min'] * (tot['fga'] + 0.44 * tot['fta'] + tot['tov'])) if r['min'] else None
            return dict(ts=ts, efg=efg, usg=usg, gmsc=r['pts'] + 0.4 * r['fgm'] - 0.7 * fga - 0.4 * (fta - r['ftm']) + 0.7 * r['orb'] + 0.3 * (r['reb'] - r['orb']) + r['stl'] + 0.7 * r['ast'] + 0.7 * r['blk'] - 0.4 * r['pf'] - r['tov'])
        tots = {t: {k: sum(r[k] for r in rs) for k in ('min', 'fga', 'fta', 'tov')} for t, rs in box.items()}; advs = {t: {r['pid']: advrow(r, tots[t]) for r in rs} for t, rs in box.items()}
        teams = {r['abbr']: r['name'] for r in db.execute('select abbr, name from teams')}
        return render_template('apps/ref_box.html', g=g, box=box, advs=advs, names=names, teams=teams)
    @app.route('/ref/pbp/<int:gid>')
    def ref_pbp(gid):
        db = public()
        if not has(db, 'sched'): abort(404)
        g = db.execute('select * from sched where id=?', (gid,)).fetchone() or abort(404); label = g['season']; cur = sim_date(db, label)
        ready = cur is not None and (cur - datetime.date.fromisoformat(g['date'])).days >= 2
        names = {r[0]: r[1] for r in db.execute('select id, name from players')}; ev = decode_events(db, gid) if ready else None
        feed = pbp.simple_pbp(ev, names, (g['away'], g['home']), seed=gid) if ev else []
        return render_template('apps/ref_pbp.html', g=g, ready=ready, feed=feed, cur=cur)

    # ---------------- Statline ----------------
    @app.route('/ask')
    def ask():
        db = public(); q = request.args.get('q', '').strip(); label = season_label(db); ans = Statline(db, label).answer(q) if q and has(db, 'box') else None
        return render_template('apps/ask.html', q=q, ans=ans, label=label, examples=['Who leads the league in points?', 'Top 5 rebounds leaders', 'Most assists in a game this season', 'Knicks last 10 games', 'Hawks vs Knicks', 'Most triple-doubles'])

    # ---------------- Pulse ----------------
    @app.route('/pulse')
    def pulse():
        db = public()
        if not has(db, 'posts'): return render_template('apps/empty.html', app='Pulse', msg='No alerts yet.')
        rows = db.execute("select p.*, a.handle, a.name from posts p join accounts a on a.id=p.account_id where p.kind in ('final','moment','milestone','injury','series','cup') and a.kind in ('bot','league','insider') order by p.ts desc, p.id desc limit 80").fetchall()
        return render_template('apps/pulse.html', rows=rows, players={r[0]: r[1] for r in db.execute('select id, name from players')})

def register_extra(app):
    @app.route('/watch/<int:gid>')
    def watch(gid):
        return render_template('apps/empty.html', app='Live game view', msg='The live view (full play-by-play, shot chart, win probability, True Time) is the next phase. For now, follow the game on Courtside.')
