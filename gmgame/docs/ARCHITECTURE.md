# Architecture (after Phase A, B and C1)
- `ingest/` builds a save folder from the league markdown: `public.db` (what a GM may see) and `private.db` (hidden ratings, baselines, corrections, team targets).
- `engine/` pure Python, seeded RNG, never imported by `app/` (a test enforces it):
  `attrs` (hidden tendencies from stat lines), `sim` (possession-level game), `league` (load, schedule, quick season), `calibrate` (fits the sim to baseline + intended win totals),
  `calendar` (82-game schedule, divisions, NBA Cup groups, back-to-back/arena rules), `standings` (tiebreakers), `season` (day loop: Cup, Play-In, playoffs, injuries, rest, resumable),
  `bios`, `progression`, `draftgen`, `offseason` (age, progress, retire, lottery, draft), `finance` (cap, tax, aprons, trade matching, contracts), `market` (re-signs, options, free agency), `owner` (revenue, profit, owner mood).
- `app/` Flask views over public data only (placeholder UI; to be redesigned).
- `tools/` audits (`audit_realism`, `audit_progression`, `run_seasons`), screenshots. `tests/` 52 tests (unittest, also pytest-compatible).
- Save layout: `saves/<name>/public.db`, `private.db`. Hidden data never enters public.db; a schema test and a page crawler guard this.
