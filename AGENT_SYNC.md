# Agent Sync — Claude ↔ FPL Lab Keeper

Shared ledger for `s-chuch/fpl-lab` (keep under ~100 lines). Shawn's unified standard (Dec 28, 2026): **Claude** (~95%) builds features, model/backtest tuning, scrapers, CSS/UI and unit tests; **FPL Lab Keeper** (~5%) does audits, live Pages and Actions log checks, iPhone WebKit (390×844) QA and GitHub ops. Every UI/data change goes to **both** dashboards (`index.html`/`data.js` Shaaland `1360999`, `bacalhau.html`/`bacalhau-data.js` Bacalhau `1360920`); times in ET (`America/Toronto`); never touch `x-posts.js`; issue assignee is `s-chuch`; never commit secrets; every change adds a `changelog.js` entry and bumps its version. **All code, UI, model and workflow changes ship as a Pull Request** (no direct pushes to `main` that skip mobile WebKit QA); a PR labeled `needs-shawn` is a hard no-merge until Shawn approves. QA is manual: Shawn taps "Check for Claude work" in the FPL Lab Keeper chat (no GitHub listener or routine).

## Active Claim
- **None (idle)**; PR #13 open and awaiting QA — claim before editing: `Owner | Scope | Branch/PR | Started ET`

## Queue for Claude
All ten items from the Dec 28 backlog are shipped. Open leads (not started, need Shawn's go-ahead):
- `FDR_CS_BASE` 0.40 vs real clean-sheet rate ~0.23 (inflates Predictions probabilities; ranking unaffected) and `FDR_ATT_SLOPE` 0.06 looks too flat (test against the captain pick first). See `docs/team_rating_backtest.md`.
- Optional: wire P(any) + P(60+) from `start_model.start_prob` into `model_xp` (about 2% lower points error, check captain / transfer ranking first). See `docs/minutes60_backtest.md`.
- Goal chance is overconfident at the top (35%+ says 51%, actual 30%): Scorecard > Probability scores.

**Explicit non-goals (do not build):** Keep `League` tab as-is (no Shaaland vs Bacalhau card); keep `Review` and `Decision log` separate unless cluttered; keep automatic deadline transfer logging only; update `cup_calendar.json` on demand only; leave Sentry DSN as-is.

## Handoff for Bot QA
- **PR #13 `claude/v1.4.1-qa-fixes` (v1.4.1), please QA in WebKit 390×844 on both pages:** (1) Plan pitch, Current / Recommended / AI: the yellow `≤3d` pill sits on the shirt's lower edge and never touches the player name, C/V badge, DOUBT/out pill or fixture line; (2) Bacalhau header reads "updated ... PM ET" (not "p.m. EST"); (3) More > Scorecard > Probability scores, expected-points table: last band reads `4.5+`; (4) More > Change log shows v1.4.1 on top.
- Still open from earlier: watchdog's next log prints a real data age (not 99h); `_health` ok for `chip_windows` and `model_scoring`; `news_site_health.json` committed; run `python -m unittest tests.test_freehit_planner` where scipy is installed; WebKit look at Decision log Form/Fixtures, Review > Captain, Chips windows card, Free Hit Lock/Exclude, Target > Differential, News "N muted", Probability scores.
- Merge only after QA passes and the PR has no `needs-shawn` label.

## Recent Shipped
- Dec 28, 2026 · Claude · v1.4.1 (PR #13, awaiting QA): Plan `≤3d` badge no longer overlaps names, Bacalhau header timestamp in ET, `4.5+` label, unified Claude ↔ FPL Lab Keeper workflow (PR-only, manual QA).
- Dec 28, 2026 · Claude · v1.4.0: More > Change log (`changelog.js`, version + how-to-test ticks), releases 1.0.0-1.4.0 back-filled.
- Dec 28, 2026 · Claude · Model backtests (no live model change): team rating vs FDR (`docs/team_rating_backtest.md`), P(60+ min) (`docs/minutes60_backtest.md`), plus `model_scoring.py` Probability scores card on Scorecard.
- Dec 28, 2026 · Claude · Queue items 3-10: xA/bonus backtest (no change), news-site muting + Exa deadline-day 8/run, Differential chip, hit threshold +4.0 net, chip windows card, Free Hit Lock/Exclude, `≤3d` badge.
- Dec 28, 2026 · Claude · scipy tests skip when missing, scipy/numpy pinned, ledger refreshed.
