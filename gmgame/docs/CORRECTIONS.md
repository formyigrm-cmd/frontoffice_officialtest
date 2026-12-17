# Owner corrections applied at ingest (Phase 0b)
Source of truth: `ingest/corrections.json` and `ingest/team_targets.json`. Original file values are kept only in private.db.

## Last-season standings (final wins)
East: NYK 61, CLE 53, PHI 52, IND 51, ATL 50, TOR 49. West: LAL 64, DAL 58, MEM 56, NOP 54, HOU 50, OKC 47.
All other teams give up the wins proportionally (league stays at 1,230 wins). Seeds 7-10 follow on record, then net margin.
Method: wins move opponent points allowed (about 2.7 wins per point of margin). Player offensive lines are untouched; team DRtg shifts on the affected players mirror the change. TOR gets an extra defensive shift.
Private identity tags for the sim: ATL defense-first/slow/cold; TOR elite defense; OKC top-heavy three-star shape; LAL big three.

## BJ Island
18.0 / 7.0 / 6.0. Lost points and rebounds move to MEM teammates by minutes with caps (season-level: +2.5 ppg max each; game-level: +8 pts max, 48 pts max in any game), assists come from teammates. Team totals are preserved in every re-attributed box score (tested). 27 of his 50 games have box lines in the file; the rest are covered at season-average level.

## Roster fill
70 generated players (names from a blended US/international pool, best-effort blacklist of real players) bring 13 short rosters to 15. Fillers have no last-season stats and are tagged "New signing".

## Public history
Earlier playoff rounds are not published (they conflict with the new seeds). Champion (MEM), Finals, and both conference finals are kept. Individual last-season box scores live in private.db for calibration only.
