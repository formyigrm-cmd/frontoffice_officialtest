import os, sys, threading, time, sqlite3
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
from app import create_app
save = os.environ['GMGAME_SAVE']; db = sqlite3.connect(save + '/public.db'); db.row_factory = sqlite3.Row
star = db.execute("select pid from box group by pid order by sum(pts) desc limit 1").fetchone()[0]
gm = db.execute("select game_id from moments where kind in ('buzzer_beater','game_winner') order by game_id desc limit 1").fetchone()
gid = gm[0] if gm else 100; d = db.execute('select date from sched where id=?', (gid,)).fetchone()[0]
pages = {'social': '/social', 'social-analysts': '/social?k=analysts', 'courtside': f'/courtside?d={d}', 'game': f'/courtside/game/{gid}', 'ref-player': f'/ref/player/{star}', 'ref-leaders': '/ref/leaders', 'ask': '/ask?q=Who+leads+the+league+in+points%3F', 'pulse': '/pulse'}
srv = make_server('127.0.0.1', 5066, create_app()); threading.Thread(target=srv.serve_forever, daemon=True).start(); time.sleep(.5)
out = sys.argv[1]; os.makedirs(out, exist_ok=True); views = {'desktop-light': (1280, 900, 'light', False), 'mobile-dark': (390, 844, 'dark', False)}
with sync_playwright() as p:
    b = p.chromium.launch()
    for vn, (w, h, scheme, full) in views.items():
        ctx = b.new_context(viewport={'width': w, 'height': h}, color_scheme=scheme, device_scale_factor=2 if w < 500 else 1); pg = ctx.new_page()
        for pn, url in pages.items():
            pg.goto('http://127.0.0.1:5066' + url); pg.wait_for_load_state('networkidle')
            ov = pg.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth'); assert ov <= 0, f'{pn} {vn} scrolls sideways by {ov}px'
            pg.screenshot(path=f'{out}/{pn}__{vn}.png')
        ctx.close()
    b.close()
print('ok', len(os.listdir(out)))
