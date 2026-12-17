# Known issues
Realism gaps (engine): overtime games ~2.5% (NBA ~5-6%); 50-point games ~3/season (NBA 5-15); triple-doubles ~55/season (NBA 100+); league turnovers/steals are high because the source file's league is.
Schedule: back-to-backs average ~16 per team (NBA ~14); longest homestand can reach 12, road trip 10.
Data: earlier playoff rounds of 2026-27 are not published; ATL/TOR "defensive" identity is limited by their offensive player lines; trade log in the file is unused; only 27 of BJ Island's 50 games have box lines.
Market: AI free agency is cap-space/exception based but has no negotiation, agent personalities, sign-and-trades, cap holds, or Bird-rights detail yet.
Not built yet: trades (AI-AI and user), morale/promises, coaches and staff, live play-by-play view, True Time worker, all reference apps except placeholder pages, social/news writing engine, scouting hub, awards voting, All-Star weekend, commissioner mode, lockout, export, tutorial, deployment.
Names: real franchise names in the file; name blacklist is best-effort; the placeholder UI is not the final design.

## Phase E part 1
- Social posts have no replies or threads yet; likes/reposts are simulated counts.
- Win Shares, BPM and VORP are house models, not the standard formulas; no tracking-style data (touches, speed) exists because the sim does not model it.
- Shot zones use distance only (the sim has no court angle), so there is no true spatial shot chart yet.
- Insider reporters only post about injuries until trades exist; their hidden reliability is stored but unused.
- The Hawks' scoring in the sim runs about 10% below the file lines because the intended 50-win record outweighs a 119-ppg offense.
- Event blobs add ~10 MB per season to the public database; old seasons need pruning for hosting quotas.
- App looks are placeholders (you said the ESPN-like look needs changing).
