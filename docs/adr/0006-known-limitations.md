# 0006. Known limitations

**Status:** Accepted

## Context

Some limitations follow from earlier decisions in this platform and are
easy to lose track of once the system is working day to day: where the
refresh pipeline physically runs, what the data source's terms allow, and
a few gaps in the data and the prediction model that were found and
recorded rather than fixed. All are worth stating plainly rather than
leaving implicit, since they bound what can be safely promised about this
system's reliability, its numbers and its future business use.

## Decision

Record these limitations explicitly as accepted, known constraints of the
current architecture:

1. **Single-desktop dependency.** The weekly refresh only runs if one
   specific Windows machine is on, connected, and has the Scheduled Task
   enabled (see `0004-local-task-scheduler-over-github-actions.md`). There
   is no redundancy, and nothing in the repo alerts anyone if a refresh
   silently stops happening. `data/last_updated.json` and
   `logs/refresh_runs.jsonl` record outcomes, and `scripts/health_check.py`
   reports on them, but only when someone runs it. Losing that machine
   pauses all data freshness until it is restored or the pipeline is moved
   elsewhere.

2. **Monetization is constrained by the data source's terms, not by a
   formal license.** The data comes from stats.nba.com, an *unofficial*
   API accessed via `nba_api` (`README.md`, "Data sources"). There is no data license,
   formal or informal, only the general expectation that heavy or
   commercial use of an unofficial, throttled endpoint is not what it is
   meant for (`DEPLOYMENT.md`, "Capacity and the monetization path": "Terms allow hobby/portfolio use; it is
   not meant for a commercial product"). This is a real constraint on any
   future monetization plan, but it is a terms-of-use risk to manage, not
   a licensing agreement to renegotiate.

3. **One conference per team-code era.** The `team_codes` seed gives each
   era of a code one conference
   (`0011-shared-core-package-and-team-codes-seed.md`), so the few
   realignments that happened within an era show the code's later
   conference: the New Orleans Hornets (`NOH`) played in the East in
   2002-03 and 2003-04 but are listed in the West, and in 1979-80 Milwaukee
   (then West) and Houston and San Antonio (then East) are listed in their
   later conferences. Standings and conference views for those seasons are
   wrong for those teams.

4. **The prediction model does not know who is injured.** `lineup-v3`
   (`0012-lineup-based-prediction-model.md`) estimates who will play from
   box scores alone. A player ruled out today still counts until he has
   missed a game, a traded player counts for his old team until he appears
   for the new one, and a rookie is unknown until his first game. Picks made
   days ahead can't see the games in between either. Its probabilities are
   also still a little too cautious: on 2023-24 to 2026-12-28 the spread it
   fits is about 13.1 points and the best one was 11.9, which costs 0.0006
   log loss. At a neutral site only the team rating drops the home edge; the
   final fit has a home-edge column of its own that it keeps, and with 11
   such games since 2005-06 there is nothing to tune that on.

   Until December 2026 this entry recorded two flaws in the earlier models,
   a fixed spread of 13.5 points and home margins predicted about 1 point
   too high. `lineup-v3` fits its spread each season, and its home margins
   were 0.1 points too high on those same games against 1.3 for `ridge-v2`.

5. **Play-by-play only accumulates from October 2026 on.** Each refresh
   now adds the season's games it doesn't hold yet (up to 120 a run).
   Before that, the file was overwritten every week with the most recent
   games, so only a handful of earlier games have play-by-play, and the
   rest have no game-flow or shot chart on the Games page. They were not
   backfilled: `ingestion/nba_ingest.py --all-pbp` can do it, at about
   1,300 API calls per season.

6. **Before 2007-08 the defensive on/off is an estimate.** From 2007-08
   on/off is the NBA's own lineup-based number (TeamPlayerOnOffSummary:
   the team's defensive rating with him on the floor and off it), shown
   from 500 minutes, for traded players too (each team weighted by his
   on-court minutes there). The NBA has no on/off before 2007-08, so for
   1996-97 to 2006-07 it is estimated as `(team - s * on) / (1 - s)`,
   where `team` is the team's season defensive rating, `on` the player's
   on-court rating and `s = minutes / (team games * 48)`, his share of the
   team's minutes (`mart_player_defense`, `on_off_source`). The estimate
   needs 500 or more minutes, one team all season (a traded player's
   on-court rating mixes two teams) and a share under 0.95, so traded
   players and players who barely sat have no on/off in those seasons.
   Both versions are noisy: on/off moves with lineups and teammates, so a
   stopper who guards stars next to the starters can look worse than he
   is. The estimate also runs larger than the NBA's number: for 2025-26
   OKC it put Holmgren at -8.5 where the NBA has -5.6. None of it replaces
   film.

## Consequences

Writing these down keeps the risks in view for anyone judging this system's
reliability or its future, instead of leaving them as tribal knowledge. It
also records them as accepted debt rather than problems already being worked
on.

For limitation 1, this would be resolved by adding staleness alerting on
`data/last_updated.json` / `logs/refresh_runs.jsonl`, or by moving the
refresh off the single desktop once a residential-IP-equivalent path
reachable from another host exists. For limitation 2, this would need to
be revisited only if the platform pursued a commercial use,
which would mean evaluating an official or licensed data provider rather
than continuing on an unofficial endpoint's implicit tolerance.

Limitation 3 is fixed by splitting the affected codes' rows in
`team_codes.csv` by season, which visibly changes old standings.
Limitation 4 needs a source of injury reports from before each game, going
back several seasons so the model can be fitted and tested with them. Limitation 5 is a backfill run, limited by the API's rate
rather than by code.
Limitation 6 is inherent to the source before 2007-08: on/off there
would need lineups rebuilt from play-by-play (possession-level
substitutions) for every game.
