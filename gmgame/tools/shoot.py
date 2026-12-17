import os, sys, threading, time
os.environ.setdefault('GMGAME_SAVE', 'saves/dev')
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
from app import create_app
srv = make_server('127.0.0.1', 5055, create_app()); threading.Thread(target=srv.serve_forever, daemon=True).start(); time.sleep(.5)
out = sys.argv[1]; os.makedirs(out, exist_ok=True)
pages = {'home': '/', 'standings': '/standings', 'team-atl': '/team/ATL', 'team-det-filled': '/team/DET', 'player-bj-island': '/player/p0001', 'leaders': '/leaders'}
views = {'desktop-light': (1280, 900, 'light'), 'desktop-dark': (1280, 900, 'dark'), 'mobile-light': (390, 844, 'light'), 'mobile-dark': (390, 844, 'dark')}
with sync_playwright() as p:
    b = p.chromium.launch()
    for vn, (w, h, scheme) in views.items():
        ctx = b.new_context(viewport={'width': w, 'height': h}, color_scheme=scheme, device_scale_factor=2 if w < 500 else 1); pg = ctx.new_page()
        for pn, url in pages.items():
            pg.goto('http://127.0.0.1:5055' + url); pg.wait_for_load_state('networkidle')
            # horizontal overflow check on body (tables scroll inside their own container)
            ov = pg.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
            assert ov <= 0, f'{pn} {vn} page scrolls sideways by {ov}px'
            pg.screenshot(path=f'{out}/{pn}__{vn}.png', full_page=False)
        ctx.close()
    b.close()
print('ok', len(os.listdir(out)), 'screenshots')
