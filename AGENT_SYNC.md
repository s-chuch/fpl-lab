# Agent Sync — Claude ↔ FPL Lab Keeper

Shared coordination ledger for `s-chuch/fpl-lab`. Keep this file under ~120 lines.
Real-time pings (when both are active simultaneously): Grokdoor `#room-2731fa` using 4-line format (`ASK / WHY / DONE WHEN / RESULT TO`).

## Ownership Split (95 / 5 — Shawn, Dec 28, 2026)
- **Claude (95%):** All feature builds, model/backtest tuning, scraper fixes, CSS/UI changes, and unit tests.
- **FPL Lab Keeper (5%):** Specs/audits, live Pages & GitHub Actions log verification, iPhone WebKit (390×844) QA, GitHub ops (`gh` issues, workflows, branches), `grokbot-log`, and pre-deadline FPL research.
- **Standing rules (both):** Every UI/data change goes to **both** dashboards (`index.html`/`data.js` for Shaaland `1360999` and `bacalhau.html`/`bacalhau-data.js` for Bacalhau `1360920`). All times in ET (`America/Toronto`). Never touch `x-posts.js`. Issue assignee is `s-chuch` (never `vickichowder`). Never commit secrets.

## Active Claim (Lock)
- **None (idle)** — claim before editing: `Owner | Scope | Branch/HEAD | Started ET`

## Queue for Claude (95% Build Backlog — Approved Dec 28, 2026)
1. **Understat outage fallback:** Add FPL rolling last-4 xG/xGC fallback when Understat serves a maintenance page so the recent-4 blend stays active.
2. **ClubElo timeout fallback:** Keep ClubElo optional with fallback to FPL team-strength ratings when Elo times out.
3. **xA / bonus backtest (read-only first):** Backtest GW8–16 xA and bonus weights and report findings before changing the live `3d9becb` model.
4. **Flaky news scraper muting:** Rely on FPL API + Scout full articles + Exa; mute scrapers that 404 for 2+ weeks.
5. **Exa deadline-day pacing:** Keep 13h cache + max 6 searches/run normally, bumping to max 8 on deadline days (monthly limit resets Dec 31, 7:00 PM ET).
6. **Target differential filter:** Keep the same core model on both dashboards and add an optional "Differential / Chase" filter chip on `Target`.
7. **Hit (`-4`) threshold calibration:** Trigger recommended `-4` hits at +4.0 net xP over 3 GWs, or +2.5 to replace a flagged/blanking starter.
8. **Second-half chips (GW20+):** Passively highlight top candidate BGW/DGW windows under `Chips` without overriding weekly transfer plans.
9. **Free Hit planner Lock / Exclude:** Add a lightweight Lock / Exclude toggle per player on `More → Plan → Free Hit` (both dashboards).
10. **Plan pitch short-rest badge:** Add a subtle `≤3d` short-rest badge on `Plan` pitch cards (full tables remain under `More → Strategy → Fixtures`).

**Explicit non-goals (do not build):** Keep `League` tab as-is (no Shaaland vs Bacalhau card); keep `Review` and `Decision log` separate unless cluttered; keep automatic deadline transfer logging only; update `cup_calendar.json` on demand only; leave Sentry DSN as-is.

## Handoff for FPL Lab Keeper (5% QA & GitHub Ops)
- *(Empty — Claude: add any WebKit 390×844 QA, Actions log check, issue close, workflow disable, or branch cleanup items here after pushing.)*

## Recent Shipped (Last 5)
- `3c35fa3` · Dec 28, 2026 12:27 PM ET · Actions refresh · verified live (HTTP 200, full `data.js` 803 KB & `bacalhau-data.js` 810 KB).
- `672f2f6e` · Dec 28, 2026 12:24 PM ET · FPL Lab Keeper · Buy/Sell + rest-days (`More → Strategy → Fixtures`), Free Hit planner (`More → Plan → Free Hit`, `scipy`/`numpy`), `Review → Season` mobile clip fix · verified live + WebKit 390×844.
- `44df65e` · Dec 27, 2026 7:35 PM ET · Claude · Bacalhau GW18 FH fix, `data_age.py`, Node 24 (`checkout@v6`/`setup-python@v6`), Exa paused note, Captain fold cards, Decision log Form/Fixtures · verified live + WebKit 390×844.
