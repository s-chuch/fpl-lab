# Agent Sync — Claude ↔ FPL Lab Keeper

Shared coordination ledger for `s-chuch/fpl-lab`. Keep this file under ~120 lines.
Real-time pings (when both are active simultaneously): Grokdoor `#room-2731fa` using 4-line format (`ASK / WHY / DONE WHEN / RESULT TO`).

## Ownership Split (95 / 5 — Shawn, Dec 28, 2026)
- **Claude (95%):** All feature builds, model/backtest tuning, scraper fixes, CSS/UI changes, and unit tests.
- **FPL Lab Keeper (5%):** Specs/audits, live Pages & GitHub Actions log verification, iPhone WebKit (390×844) QA, GitHub ops (`gh` issues, workflows, branches), `grokbot-log`, and pre-deadline FPL research.
- **Standing rules (both):** Every UI/data change goes to **both** dashboards (`index.html`/`data.js` for Shaaland `1360999` and `bacalhau.html`/`bacalhau-data.js` for Bacalhau `1360920`). All times in ET (`America/Toronto`). Never touch `x-posts.js`. Issue assignee is `s-chuch` (never `vickichowder`). Never commit secrets. **Every change adds a `changelog.js` entry and bumps its version** (More > Change log).

## Active Claim (Lock)
- **None (idle)** — claim before editing: `Owner | Scope | Branch/HEAD | Started ET`

## Queue for Claude (95% Build Backlog — Approved Dec 28, 2026)
All ten items are shipped (Dec 28, 2026):
1. ~~Understat outage fallback~~ — done (cached windows faded by age; ESPN/PL volume fallbacks).
2. ~~ClubElo timeout fallback~~ — done (6s timeout, retry, stale cache).
3. ~~xA / bonus backtest~~ — done, read-only: no model change (`docs/xa_bonus_backtest.md`, `calibrate_xa_bonus.py`).
4. ~~Flaky news scraper muting~~ — done (`news_site_health.json`, 14 failing days to mute, re-probe every 3 days).
5. ~~Exa pacing~~ — done (6/run, 11h cache, cap guard 595; 8/run within 24h of a deadline).
6. ~~Target Differential chip~~ — done (under 10% owned, ordered by xP).
7. ~~Hit threshold~~ — done (`HIT_NET_MIN` 4.0 / `HIT_NET_MIN_FLAGGED` 2.5 over 3 GWs; backtest in `docs/decision_backtest.md`).
8. ~~Second-half chip windows~~ — done (advisory `chip_windows`).
9. ~~Free Hit Lock / Exclude~~ — done (browser-side re-optimise, sessionStorage).
10. ~~Plan pitch `≤3d` short-rest badge~~ — done.

**Explicit non-goals (do not build):** Keep `League` tab as-is (no Shaaland vs Bacalhau card); keep `Review` and `Decision log` separate unless cluttered; keep automatic deadline transfer logging only; update `cup_calendar.json` on demand only; leave Sentry DSN as-is.

## Handoff for FPL Lab Keeper (5% QA & GitHub Ops)
- Check the next watchdog log prints a real data age (not 99h); WebKit 390×844 look at Decision log Form/Fixtures, Review > Captain.
- WebKit 390×844: Plan > Chips and Strategy > Chips & Hits "Blank / double windows" card (empty until a blank/double GW enters the 8-GW swing); after the next refresh check `_health.chip_windows` is ok.
- WebKit 390×844: More → Plan → Free Hit Lock/Exclude (both pages; reload keeps choices; 3 locked GKP shows a message); Plan pitch `≤3d` badge; Target > Differential chip; News card "N muted".
- Actions: run `python -m unittest tests.test_freehit_planner` where scipy is installed; confirm next refresh `_health` ok for `chip_windows`, and that `news_site_health.json` is committed.
- WebKit 390×844: More > Scorecard > folded "Probability scores" card (both pages). After next refresh confirm `_health.model_scoring` ok.
- WebKit 390×844: More > Change log (tick, reload, tick stays; newest release open).
- *(Claude: add any WebKit 390×844 QA, Actions log check, issue close, workflow disable, or branch cleanup items here after pushing.)*

## Recent Shipped (Last 5)
- Dec 28, 2026 · Claude · v1.4.0: More > Change log (`changelog.js`, version + how-to-test ticks), releases 1.0.0-1.4.0 back-filled.
- Dec 28, 2026 · Claude · Model backtests (no live model change): team rating vs FDR (`docs/team_rating_backtest.md`), P(60+ min) (`docs/minutes60_backtest.md`), plus `model_scoring.py` Probability scores card on Scorecard.
- Dec 28, 2026 · Claude · Queue items 3-10: xA/bonus backtest (no change), news-site muting + Exa deadline-day 8/run, Differential chip, hit threshold +4.0 net, chip windows card, Free Hit Lock/Exclude, `≤3d` badge.
- Dec 28, 2026 · Claude · scipy tests skip when missing, scipy/numpy pinned, ledger refreshed.
- `21990f3` · Dec 28, 2026 · Claude · Review > Captain overhaul.
- `672f2f6e` · Dec 28, 2026 12:24 PM ET · FPL Lab Keeper · Buy/Sell + rest-days, Free Hit planner, Season mobile clip fix.
- `44df65e` · Dec 27, 2026 7:35 PM ET · Claude · Bacalhau GW18 FH fix, `data_age.py`, Node 24, Exa paused note, Decision log Form/Fixtures.
