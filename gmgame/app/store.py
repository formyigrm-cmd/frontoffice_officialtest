"""PUBLIC data access only. This module (and everything under app/) must never import or open private.db."""
import os, sqlite3
def public():
    path = os.path.join(os.environ.get('GMGAME_SAVE', 'saves/dev'), 'public.db')
    c = sqlite3.connect(f'file:{path}?mode=ro', uri=True); c.row_factory = sqlite3.Row
    return c
