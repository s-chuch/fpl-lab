# Agent Sync — Claude ↔ FPL Lab Keeper

Shared ledger for `s-chuch/fpl-lab` (keep under ~100 lines). Shawn's unified standard (Dec 28, 2026): **Claude** (~95%) builds features, model/backtest tuning, scrapers, CSS/UI and unit tests; **FPL Lab Keeper** (~5%) does audits, live Pages and Actions log checks, iPhone WebKit (390×844) QA and GitHub ops. Every UI/data change goes to **both** dashboards (`index.html`/`data.js` Shaaland `1360999`, `bacalhau.html`/`bacalhau-data.js` Bacalhau `1360920`); times in ET (`America/Toronto`); never touch `x-posts.js`; issue assignee is `s-chuch`; never commit secrets; every change adds a `changelog.js` entry and bumps its version. **All code, UI, model and workflow changes ship as a Pull Request** (no direct pushes to `main` that skip mobile WebKit QA); a PR labeled `needs-shawn` is a hard no-merge until Shawn approves. **Claude is in charge of QA** (Shawn, Dec 29): Claude runs the QA checks on every PR and posts a QA report as a PR comment; iPhone WebKit is not available in Claude's sandbox, so those checks stay with Shawn / FPL Lab Keeper (no GitHub listener or routine).

## Active Claim
- **None (idle)**; PR #15 (v1.6.0 News) and PR #16 (docs, QA ownership) open — claim before editing: `Owner | Scope | Branch/PR | Started ET`

## Queue for Claude
- **APPROVED by Shawn, Dec 29, 2026 · v1.6.0 Intel > News overhaul** (v1.5.0 is merged; built in PR #15, awaiting two things: the design decisions and a real iPhone WebKit check). Rebuild `renderNews()` on BOTH dashboards, each with its own squad and targets; PR only, no merge before WebKit QA.
  - Replace the Agreed/Emerging themes with two groups, **My squad** and **Transfer targets** (planner buys + Target list), each with four sections: (1) **Confirmed injuries** from official FPL status, chance, news and expected return, confirmed out first and doubts separate; (2) **Best captain picks**, top 3 for next GW by existing xP, matching the Plan captain for My squad; (3) **Most likely to score** by existing goal chance plus penalty duty, ranked without overstating the %; (4) **Good and bad players**, keep/start vs bench/sell for My squad and buy vs avoid for targets, from xP, form and fixtures, consistent with the plan, never calling a flagged or "sell" player good.
  - Each row: player, fixture, key number, one plain reason, source and ET time; a short "None" line when empty. About 3 iPhone screens collapsed.
  - Cleanup: reuse existing model outputs (no model changes); match by FPL player id and split same surnames (Dango vs Ipswich Ouattara); drop other players' quotes, "READ MORE", duplicates and "no clear view" items; hide news older than 72h or from before the last deadline, including stale Exa; free sources only, no X, Exa within budget; fix Bacalhau "Theirs" for its own players and the raw `${...}` stale message in `labNews()`; Plan FPL NEWS accordion shows My squad highlights; DOUBT pills stay under names on the pitch only.
  - Add tests and a `changelog.js` entry, run the full suite, and list QA checks under Handoff for Bot QA.

The three leads from the last backtests are done in the v1.5.0 PR (clean-sheet level, attack slope, minutes model). Remaining:
- Goal chance is overconfident at the top (35%+ says 51%, actual 30%): Scorecard > Probability scores.

**Explicit non-goals (do not build):** Keep `League` tab as-is (no Shaaland vs Bacalhau card); keep `Review` and `Decision log` separate unless cluttered; keep automatic deadline transfer logging only; update `cup_calendar.json` on demand only; leave Sentry DSN as-is.

## Handoff for Bot QA
- **v1.5.0 model (PR #14) is MERGED (Dec 30, after Claude's QA).** Not covered by Claude's QA (no WebKit in the sandbox): real iPhone WebKit 390×844 on both pages: Target Overview and Plan > Transfers sensible, More > Predictions best clean-sheet club BHA about 48% (raw chance; the displayed figure restarts without the old 0.88 scale), More > Scorecard > Model learning shows the old corrections labelled `old fit · 0/150 new`. After the next refresh on `main`: `learned.json` has `model: m2` and a `bridge`, no failed `_health` section.
- v1.4.1 (PR #13) is merged: if not already done, confirm in WebKit 390×844 that the `≤3d` pill sits on the shirt's lower edge (Current / Recommended / AI), Bacalhau header reads PM ET, Probability scores band reads `4.5+`.
- Still open from earlier: watchdog's next log prints a real data age (not 99h); `_health` ok for `chip_windows` and `model_scoring`; `news_site_health.json` committed; run `python -m unittest tests.test_freehit_planner` where scipy is installed; WebKit look at Decision log Form/Fixtures, Review > Captain, Chips windows card, Free Hit Lock/Exclude, Target > Differential, News "N muted", Probability scores.
- Claude runs QA and posts a report on each PR; merge only after QA passes and the PR has no `needs-shawn` label (Shawn's go-ahead where required).

## Recent Shipped
- Dec 30, 2026 · Claude · v1.5.1 (PR #16, docs only): Claude is in charge of QA. v1.5.0 model update (PR #14) merged after QA round 1 fixes.
- Dec 28, 2026 · Claude · v1.5.0 (PR #14, merged Dec 30): clean-sheet level 0.23, attack slope 0.20, P(any)+P(60+) minutes model, MODEL_TAG m2 with the old line bridged.
- Dec 28, 2026 · Claude · v1.4.1 (PR #13, merged by Shawn Dec 28): Plan `≤3d` badge no longer overlaps names, Bacalhau header timestamp in ET, `4.5+` label, unified Claude ↔ FPL Lab Keeper workflow (PR-only, manual QA).
- Dec 28, 2026 · Claude · v1.4.0: More > Change log (`changelog.js`, version + how-to-test ticks), releases 1.0.0-1.4.0 back-filled.
- Dec 28, 2026 · Claude · Model backtests (no live model change): team rating vs FDR (`docs/team_rating_backtest.md`), P(60+ min) (`docs/minutes60_backtest.md`), plus `model_scoring.py` Probability scores card on Scorecard.
- Dec 28, 2026 · Claude · Queue items 3-10: xA/bonus backtest (no change), news-site muting + Exa deadline-day 8/run, Differential chip, hit threshold +4.0 net, chip windows card, Free Hit Lock/Exclude, `≤3d` badge.
