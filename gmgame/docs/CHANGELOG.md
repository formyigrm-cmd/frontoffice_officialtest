# Changelog
## Phase E part 1 (2026-12-17)
- Sim emits a complete verified event stream (every shot, free throw, rebound, turnover, foul, lineup, substitution); points rebuilt from events match every box score, and recording never changes a result.
- `pubstats/`: play-by-play renderer, key moments, lineup/on-off/clutch replay, advanced stats (TS, eFG, USG, rebound/assist/steal/block/turnover rates, PER, Game Score, house-model WS/BPM/VORP), Statline question engine. Reads public tables only.
- Writing engine (grammar, personas, de-duplication) and feed generator: final-score bots, beat recaps, fans, analysts, insiders, milestones, game-winners, streaks, series, injuries, recaps, weekly power rankings.
- Apps: Chatter, Courtside, Hoopsheet, Statline, Pulse. Reference play-by-play posts two days late. Mobile-safe.
- Tests: 69 passing (adds 17). Season with feed: ~17 seconds.
