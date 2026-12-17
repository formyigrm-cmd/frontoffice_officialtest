# Roadmap (updated after Phase E part 1)

## Done (tests: 69 passing)
- **0** League ingest, audit, hidden/public split. **A** Sim engine, calibration to your baseline and intended win totals, progression, retirement, draft classes, lottery.
- **B** Calendar and season loop: divisions, NBA Cup, injuries, rest, Play-In, 2-2-1-1-1 playoffs, resumable. **C1** Cap/tax/aprons, trade-matching rules, contracts, AI re-signing and free agency, revenue/profit, owner mood.
- **E1** Event stream (every play, lineups, subs), simplified play-by-play, key moments, on/off, lineups, clutch, shot zones; writing engine and feed generator (8,000+ posts and ~470 recaps per season); apps: **Chatter** (social), **Courtside** (scores, game pages, recaps, injuries), **Hoopsheet** (advanced stats, game logs, splits, delayed play-by-play), **Statline** (ask in plain English), **Pulse** (alerts).

## Next (in order)
1. **E2** Remaining apps: fantasy (leagues, drafts, waivers, matchups), props/lines with virtual currency, Shootaround (daily show columns), League Pass-style browser, Transactions/Insider with reliable and unreliable reporters (needs trades), team websites, in-game inbox. Replies and threads on posts. MVP ladder and weekly awards pages. Playoff bracket page.
2. **C2** Trades (AI-AI with deadline and offseason peaks, trade block, untouchables, picks and protections), negotiation, morale, promises, coaches and staff, owner firing, GM reputation. Feeds Insider and the social feed.
3. **D** Live game view (full narration, shot chart, win probability, lead tracker), True Time background worker with pause/resume and notifications.
4. **F** Draft and scouting hub, scouts of different quality, mocks that move, combine, workouts, G League.
5. **G** Awards with simulated voters, Hall of Fame, All-Star weekend.
6. **H** Commissioner mode, lockout, AI commissioner.
7. **I** New UI (the current look is a placeholder), tutorial, settings, whole-league Markdown export, PythonAnywhere deployment, tuning pass against the realism audits.

## Open decisions
- Hawks/Raptors: keep file stat lines exact (Hawks look like a 58-win team) or trim their scoring about 10% so the sim matches your intended 50 wins. Current default: records win.
- Earlier 2026-27 playoff rounds are not published.
- Real franchise names are still in the file; a rename/original-name layer is not built.
