# League file audit: GM-Lab-league-full-day177.md (Phase 0)

Parsed with `tools/parse_league.py`, checked with `tools/audit_league.py`.

## What the file contains
30 teams (15 East / 15 West), 375 player stat lines (2026-27 per game), 30 rosters with an overall rating (41-99), 45 injury rows, 1,214 box-scored games (Oct 20, 2026 to Apr 14, 2027), a 15-series playoff log (champion: Memphis), 36 trades and awards lines. The user's team is Atlanta.

## Findings
1. **16 games missing.** 1,214 box-scored games vs 1,230 expected. Teams have 80-82 games in the box scores; standings show 82 for all. Standings are treated as authoritative (14 teams show 1-2 fewer wins from box scores than standings).
2. **Duplicate names, distinct players.** Bradley Pickett (WAS PG 37 GP / CHI PG 82 GP) and Dwayne Barron (SAC PG / MIL C) have different stat lines. Imported as separate players with unique ids.
3. **Short rosters.** 5 teams list only 9 players (DET, MIN, PHX, SAS, UTA); max is 18. Minimum roster rules need free-agent fill or a generated depth pool before a season can run.
4. **Trade log does not match rosters.** Only 1 of 25 acquired players sits on the acquiring team in the roster snapshot (e.g. BJ Island is listed on both a MEM roster and as moving MEM to NOP). Default: rosters are truth; the log is history only; pick ownership is not reconstructed from it (every team owns its own picks) unless you say otherwise.
5. **Team minutes** sum to 230-260 per game (expected ~240), because traded players have split lines.
6. **Missing fields** (to be generated, not guessed from the file): age, birth date, height/weight, contract, draft year/college, personality traits, potential, attribute breakdowns (file has one overall number only), coaches, staff, arenas, owner.
7. **Box-score points reconcile** with team scores in all sampled games (800/800 sides).

## Applied corrections
- **BJ Island (MEM):** file 32.5/7.6/4.3 in 50 GP replaced with 18.0/7.0/6.0 (shooting/usage scaled down to match). Original values live only in private.db. Trait added: high trade value to bad/rebuilding teams only.
- Effect: the scoring leader becomes Nikola Krejci (29.7). Box scores of his 50 games still carry the old line; plan is to re-attribute his points to teammates while keeping team scores fixed (needs your OK).

## Design notes taken from owner feedback
- Basketball IQ rises with age; primarily-scoring guards drift toward playmaking in their youth-to-mid-30s window (progression engine, Phase A).
- Last season stats are public history; career stats are saved; the file feeds the hidden baseline; GMs also see fallible stat projections.
