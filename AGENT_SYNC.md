# Agent Sync — Claude ↔ FPL Lab Keeper

Shared coordination ledger for `s-chuch/fpl-lab`. Keep this file under ~120 lines.
Real-time pings (when both are active simultaneously): Grokdoor `#room-2731fa` using 4-line format (`ASK / WHY / DONE WHEN / RESULT TO`).

## Ownership Split (95 / 5 — Shawn, Dec 28, 2026)
- **Claude (95%):** All feature builds, model/backtest tuning, scraper fixes, CSS/UI changes, and unit tests.
- **FPL Lab Keeper (5%):** Specs/audits, live Pages & GitHub Actions log verification, iPhone WebKit (390×844) QA, GitHub ops (`gh` issues, workflows, branches), `grokbot-log`, and pre-deadline FPL research.
- **Standing rules (both):** Every UI/data change goes to **both** dashboards (`index.html`/`data.js` for Shaaland `1360999` and `bacalhau.html`/`bacalhau-data.js` for Bacalhau `1360920`). All times in ET (`America/Toronto`). Never touch `x-posts.js`. Issue assignee is `s-chuch` (never `vickichowder`). Never commit secrets.

## Active Claim (Lock)
- Claude | Queue items 3,4,5,6,7,8,9,10 (parallel worktrees, merged to main) | main | Dec 28, 2026 ~2:00 PM ET

## Queue for Claude (95% Build Backlog — Approved Dec 28, 2026)
1. ~~Understat outage fallback~~ — done (cached windows faded by age; ESPN/PL volume fallbacks).
2. ~~ClubElo timeout fallback~~ — done (6s timeout, retry, stale cache).
3. **xA / bonus backtest (read-only first):** Backtest GW8–16 xA and bonus weights and report findings before changing the live `3d9becb` model.
4. ~~Flaky news scraper~~ — partly done (Scout full text, Fix/Hub URL discovery); muting not built.
5. ~~Exa pacing~~ — done (6/run, 11h cache, cap guard 595); deadline-day bump to 8 not built.
6. **Target differential filter:** Keep the same core model on both dashboards and add an optional "Differential / Chase" filter chip on `Target`.
7. **Hit (`-4`) threshold calibration:** Trigger recommended `-4` hits at +4.0 net xP over 3 GWs, or +2.5 to replace a flagged/blanking starter.
8. ~~Second-half chips (GW20+)~~ — done (advisory `chip_windows` card under Plan > Chips and Strategy > Chips & Hits; no effect on plans / AI chips).
7. ~~Hit (`-4`) threshold~~ — done (`HIT_NET_MIN` 4.0 / `HIT_NET_MIN_FLAGGED` 2.5 over 3 GWs, AI team + planner; backtest in `docs/decision_backtest.md`).
8. **Second-half chips (GW20+):** Passively highlight top candidate BGW/DGW windows under `Chips` without overriding weekly transfer plans.
9. **Free Hit planner Lock / Exclude:** Add a lightweight Lock / Exclude toggle per player on `More → Plan → Free Hit` (both dashboards).
8. **Second-half chips (GW20+):** Passively highlight top candidate BGW/DGW windows under `Chips` without overriding weekly transfer plans.
9. ~~**Free Hit planner Lock / Exclude:**~~ done — Add a lightweight Lock / Exclude toggle per player on `More → Plan → Free Hit` (both dashboards).
10. **Plan pitch short-rest badge:** Add a subtle `≤3d` short-rest badge on `Plan` pitch cards (full tables remain under `More → Strategy → Fixtures`).
10. ~~**Plan pitch short-rest badge:** Add a subtle `≤3d` short-rest badge on `Plan` pitch cards (full tables remain under `More → Strategy → Fixtures`).~~ — done.

**Explicit non-goals (do not build):** Keep `League` tab as-is (no Shaaland vs Bacalhau card); keep `Review` and `Decision log` separate unless cluttered; keep automatic deadline transfer logging only; update `cup_calendar.json` on demand only; leave Sentry DSN as-is.

## Handoff for FPL Lab Keeper (5% QA & GitHub Ops)
- Check the next watchdog log prints a real data age (not 99h); WebKit 390×844 look at Decision log Form/Fixtures, Review > Captain.
- WebKit 390×844: Plan > Chips and Strategy > Chips & Hits "Blank / double windows" card (empty until a blank/double GW enters the 8-GW swing); after the next refresh check `_health.chip_windows` is ok.
- *(Claude: add any WebKit 390×844 QA, Actions log check, issue close, workflow disable, or branch cleanup items here after pushing.)*

## Recent Shipped (Last 5)
- Dec 28, 2026 · Claude · Second-half chip windows card (`chip_windows.py`, both dashboards, advisory).
- Free Hit planner Lock / Exclude: WebKit 390×844 look at More → Plan → Free Hit on both pages (buttons wrap under names; lock, exclude, reload keeps them; 3 locked GKP shows a message). Run `python -m unittest tests.test_freehit_planner` where scipy is installed (MILP lock tests skip locally).
- *(Claude: add any WebKit 390×844 QA, Actions log check, issue close, workflow disable, or branch cleanup items here after pushing.)*

## Recent Shipped (Last 5)
- Dec 28, 2026 · Claude · Free Hit planner Lock / Exclude (browser re-optimise, sessionStorage, MILP accepts locked/excluded).
- Dec 28, 2026 · Claude · Plan pitch `≤3d` short-rest badge (both dashboards, all three pitch modes).
- Dec 28, 2026 · Claude · Hit (-4) threshold: net +4.0 xP over 3 GWs (+2.5 for a flagged / blank starter) for the AI team and Plan planner, reason shown on each hit; `calibrate_hits.py`.
- Dec 28, 2026 · Claude · scipy tests skip when missing, scipy/numpy pinned, this ledger refreshed.
- `21990f3` · Dec 28, 2026 · Claude · Review > Captain overhaul (Bench-style fold cards, AI captain, process/variance tags).
- `3c35fa3` · Dec 28, 2026 12:27 PM ET · Actions refresh · verified live (HTTP 200, full `data.js` 803 KB & `bacalhau-data.js` 810 KB).
- `672f2f6e` · Dec 28, 2026 12:24 PM ET · FPL Lab Keeper · Buy/Sell + rest-days (`More → Strategy → Fixtures`), Free Hit planner (`More → Plan → Free Hit`, `scipy`/`numpy`), `Review → Season` mobile clip fix · verified live + WebKit 390×844.
- `44df65e` · Dec 27, 2026 7:35 PM ET · Claude · Bacalhau GW18 FH fix, `data_age.py`, Node 24 (`checkout@v6`/`setup-python@v6`), Exa paused note, Captain fold cards, Decision log Form/Fixtures · verified live + WebKit 390×844.
