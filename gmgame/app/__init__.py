import hashlib
from flask import Flask, render_template, abort, request
from .store import public
from .scouting import notes

APPS = [('Front Office', '/', True), ('Courtside', '/courtside', True), ('Hoopsheet', '/ref', True), ('Statline', '/ask', True), ('Pulse', '/pulse', True), ('Roster Room', None, False),
        ('Lines', None, False), ('Chatter', '/social', True), ('Draft Room', None, False), ('Shootaround', None, False), ('Tipoff TV', None, False), ('Wire', None, False), ('Inbox', None, False)]
LEADER_CATS = [('Points', 'pts'), ('Rebounds', 'reb'), ('Assists', 'ast'), ('Steals', 'stl'), ('Blocks', 'blk'), ('True shooting %', 'ts')]

def create_app():
    app = Flask(__name__)

    @app.template_filter('f1')
    def f1(v): return '–' if v is None else f'{v:.1f}'
    @app.template_filter('hue')
    def hue(s): return int(hashlib.md5(str(s).encode()).hexdigest()[:4], 16) % 360
    @app.template_filter('initials')
    def initials(n):
        parts = [p for p in n.replace('.', '').split() if p not in ('Jr', 'II', 'III', 'IV')]
        return (parts[0][0] + (parts[-1][0] if len(parts) > 1 else '')).upper()
    @app.template_filter('pct')
    def pct(w, l): return f'{w / (w + l):.3f}'.lstrip('0')
    @app.template_filter('ordinal')
    def ordinal(n): return f'{n}{"th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")}'

    @app.context_processor
    def inject():
        db = public(); me = db.execute("SELECT * FROM teams WHERE is_user=1").fetchone()
        return dict(apps=APPS, me=me, season=db.execute("SELECT v FROM meta WHERE k='season'").fetchone()[0])

    def leaders(db, stat, n=5):
        return db.execute(f'SELECT p.id,p.name,p.team,s.{stat} v FROM players p JOIN season_stats s ON s.player_id=p.id WHERE s.gp>=41 AND s.mpg>=15 AND s.{stat} IS NOT NULL ORDER BY s.{stat} DESC LIMIT ?', (n,)).fetchall()

    @app.route('/')
    def home():
        db = public(); me = db.execute('SELECT * FROM teams WHERE is_user=1').fetchone()
        top = db.execute('SELECT p.id,p.name,p.pos,s.pts,s.reb,s.ast,s.ts FROM players p JOIN season_stats s ON s.player_id=p.id WHERE p.team=? ORDER BY s.mpg*s.gp DESC LIMIT 4', (me['abbr'],)).fetchall()
        teams = db.execute('SELECT * FROM teams ORDER BY conf, seed').fetchall()
        inj = db.execute('SELECT p.id,p.name,p.team,p.games_out FROM players p WHERE games_out>0 ORDER BY games_out DESC LIMIT 8').fetchall()
        series = db.execute("SELECT text FROM history WHERE kind='series'").fetchall()
        return render_template('home.html', top=top, east=[t for t in teams if t['conf'] == 'East'][:6], west=[t for t in teams if t['conf'] == 'West'][:6], inj=inj, series=series,
                               champ=db.execute("SELECT text FROM history WHERE kind='champion'").fetchone()[0], lead=[(n, k, leaders(db, k, 3)) for n, k in LEADER_CATS[:4]])

    @app.route('/standings')
    def standings():
        db = public(); teams = db.execute('SELECT * FROM teams ORDER BY conf, seed').fetchall()
        view = request.args.get('v', 'East' if (db.execute('SELECT conf FROM teams WHERE is_user=1').fetchone()[0] == 'East') else 'West')
        rows = [t for t in teams if t['conf'] == view] if view in ('East', 'West') else sorted(teams, key=lambda t: (-t['w'], -t['mov']))
        lead = rows[0]
        return render_template('standings.html', rows=rows, view=view, lead=lead)

    @app.route('/team/<abbr>')
    def team(abbr):
        db = public(); t = db.execute('SELECT * FROM teams WHERE abbr=?', (abbr.upper(),)).fetchone() or abort(404)
        roster = db.execute('SELECT p.id,p.name,p.pos,p.games_out,p.status,s.gp,s.mpg,s.pts,s.reb,s.ast,s.ts FROM players p LEFT JOIN season_stats s ON s.player_id=p.id WHERE p.team=? ORDER BY COALESCE(s.mpg*s.gp,-1) DESC', (t['abbr'],)).fetchall()
        mx = max([r['pts'] or 0 for r in roster] + [1]); allt = db.execute('SELECT * FROM teams').fetchall()
        rank = lambda key, rev: 1 + sum(1 for x in allt if (x[key] > t[key] if rev else x[key] < t[key]))
        return render_template('team.html', t=t, roster=roster, mx=mx, rk=dict(ppg=rank('ppg', True), opp=rank('opp_ppg', False), net=rank('mov', True), pace=rank('pace', True)))

    @app.route('/player/<pid>')
    def player(pid):
        db = public(); p = db.execute('SELECT * FROM players WHERE id=?', (pid,)).fetchone() or abort(404)
        stats = db.execute('SELECT * FROM season_stats WHERE player_id=? ORDER BY season DESC', (pid,)).fetchall()
        t = db.execute('SELECT * FROM teams WHERE abbr=?', (p['team'],)).fetchone()
        return render_template('player.html', p=p, stats=stats, t=t, notes=notes(stats[0] if stats else {'gp': None, 'mpg': None}))

    @app.route('/leaders')
    def leaders_page():
        db = public(); return render_template('leaders.html', cats=[(n, k, leaders(db, k, 10)) for n, k in LEADER_CATS])

    @app.route('/search')
    def search():
        q = request.args.get('q', '').strip(); db = public(); pl = tm = []
        if q:
            like = f'%{q}%'
            pl = db.execute('SELECT p.id,p.name,p.pos,p.team FROM players p WHERE p.name LIKE ? ORDER BY p.name LIMIT 30', (like,)).fetchall()
            tm = db.execute('SELECT * FROM teams WHERE name LIKE ? OR abbr LIKE ?', (like, like)).fetchall()
        return render_template('search.html', q=q, pl=pl, tm=tm)
    from .apps import register, register_extra
    register(app); register_extra(app)
    return app
