// Change log shown on More > Change log (both dashboards). NEWEST RELEASE FIRST.
// Every change that reaches the pages adds an entry here and bumps `version` (see CLAUDE.md "Change log").
// Versioning: MAJOR = a rebuilt area, MINOR = a new feature or model change, PATCH = a fix or wording.
// Each change: area (where it lives), text (what changed), test (what to do to check it).
// Keep the object below strict JSON (double-quoted keys): tests/test_changelog.py parses it.
window.FPL_CHANGELOG = {
  "version": "1.4.2",
  "releases": [
    { "version": "1.4.2", "date": "2026-12-29", "title": "QA ownership (docs only)",
      "changes": [
        { "area": "Docs only (no app change)", "text": "Claude is now in charge of QA: it runs the checks on every Pull Request and posts a QA report as a PR comment; WebKit checks stay with Shawn / FPL Lab Keeper because the sandbox has no WebKit.", "test": "Nothing to check on the page; see the QA report comment on each PR and the rules at the top of CLAUDE.md." }
      ] },
    { "version": "1.4.1", "date": "2026-12-28", "title": "QA fixes and the Pull Request workflow",
      "changes": [
        { "area": "Plan pitch (both dashboards)", "text": "The yellow ≤3d short-rest pill now sits on the lower edge of the shirt, so it no longer covers the player name, the C/V badge, the DOUBT or out pill, or the fixture line (Current, Recommended and AI views, bench too).", "test": "Plan > GW team in each of Current, Recommended and AI at 390 px: every ≤3d pill is on the shirt hem and the name below is fully readable." },
        { "area": "Bacalhau header", "text": "The 'updated' time under the team name now reads like '... PM ET' (same as Shaaland) instead of 'p.m. EST'.", "test": "Open bacalhau.html: the line under the title ends in ET, not EST." },
        { "area": "More > Scorecard > Probability scores", "text": "The top expected-points band label read '4.5-+'; it now reads '4.5+'.", "test": "Open the Expected pts table: the last row starts with 4.5+." },
        { "area": "Docs only (no app change)", "text": "Unified Claude and FPL Lab Keeper workflow: AGENT_SYNC.md has four sections (Active Claim, Queue for Claude, Handoff for Bot QA, Recent Shipped); all changes go through a Pull Request; a PR labeled needs-shawn is never merged until Shawn approves; QA is manual; old chat-room references removed.", "test": "Nothing to check on the page; read AGENT_SYNC.md and the top of CLAUDE.md." }
      ] },
    { "version": "1.4.0", "date": "2026-12-28", "title": "Model backtests, probability scores and this change log",
      "changes": [
        { "area": "More > Change log", "text": "New page: version number, every release and what to check. Tick a test to mark it checked (kept in this browser only).", "test": "Open More > Change log; the newest release is open, tick a box, reload, the tick stays." },
        { "area": "More > Scorecard > Probability scores", "text": "Folded card scoring the model's chances against what happened: Brier score, skill vs the base rate, calibration buckets, expected-points error by band and position, model top 10 vs Target top 10 (GW8 on).", "test": "Open it; goal-or-assist, DEFCON and start rows show a Reading (better / same / worse) and 'n too small' where under 30 rows. Same numbers on both dashboards by design." },
        { "area": "Docs only (no app change)", "text": "Backtests with no model change: team ratings vs FDR (docs/team_rating_backtest.md), P(60+ minutes) vs P(start) (docs/minutes60_backtest.md), xA and bonus terms (docs/xa_bonus_backtest.md).", "test": "Nothing to check on the page; read the docs if you want the numbers." }
      ] },
    { "version": "1.3.0", "date": "2026-12-28", "title": "Queue items: Differential, hits, chip windows, Free Hit lock, short rest",
      "changes": [
        { "area": "Target > Differential", "text": "New filter chip: players under 10% owned, best expected points first, each card shows 'N% owned'.", "test": "Target > Differential: the list is ordered by xP and everyone shown is under 10% owned; your own players are not listed." },
        { "area": "Plan and AI team: -4 hits", "text": "A hit is only recommended when the swap adds at least +4.0 expected points over 3 gameweeks after the 4-point cost (+2.5 when selling a flagged or blanking starter). Each hit shows its reason.", "test": "On the Plan transfer card and More > AI team > Plan, a hit move reads like '-4 hit: +9.1 over 3 gameweeks, +5.1 after the 4 (needs +4.0)'. Expect hits to appear more often than before." },
        { "area": "Plan > Chips and More > Strategy > Chips & Hits", "text": "Advisory 'Blank / double windows' card: best 3 gameweeks per held chip. It never changes plans or AI chip decisions.", "test": "Open Plan > Chips: with no blank or double in the known fixtures it says nothing to highlight yet. It fills in once a blank or double enters the 8-week window." },
        { "area": "More > Plan > Free Hit", "text": "Lock and Exclude buttons on every player; the squad re-optimises in the browser, choices survive a reload, impossible choices show a message.", "test": "Lock a player, exclude another, reload: both stay. Lock 3 goalkeepers: a message appears and the squad does not change. Clear all restores the original squad." },
        { "area": "Plan pitch cards", "text": "Small yellow '≤3d' badge on a player whose club plays again within 3 days of its last match.", "test": "Plan pitch in Current, Recommended and AI modes: badge sits above the name and shirts do not move at 390 px." },
        { "area": "News and Exa", "text": "Exa may use 8 searches per run within 24h of a deadline (6 otherwise, never past the monthly guard). A news site failing for 14 days is muted and re-checked every 3 days.", "test": "News card may show 'N muted'. Exa stays paused until Jan 1 00:00 UTC (7:00 PM ET on Dec 31)." }
      ] },
    { "version": "1.2.0", "date": "2026-12-28", "title": "Buy/Sell windows, rest days and Free Hit planner (added by FPL Lab Keeper)",
      "changes": [
        { "area": "More > Strategy > Fixtures", "text": "Buy / Sell fixture windows and rest-days rotation flags.", "test": "Open the Fixtures tab; windows and rest-day flags show per club." },
        { "area": "More > Plan > Free Hit", "text": "Free Hit planner: best 15 per gameweek from the model, exact squad choice within budget.", "test": "Switch gameweek pills; squad stays legal (2 GKP, 5 DEF, 5 MID, 3 FWD, max 3 per club, within budget)." },
        { "area": "Review > Season", "text": "Mobile fix so the gameweek log no longer clips on a 390 px phone.", "test": "Review > Season at 390 px: right-hand column stays inside the card." },
        { "area": "Workflow", "text": "AGENT_SYNC.md coordination file for Claude and FPL Lab Keeper; scipy and numpy pinned for the Free Hit planner.", "test": "Actions refresh run installs scipy and stays green." }
      ] },
    { "version": "1.1.0", "date": "2026-12-28", "title": "Review > Captain overhaul",
      "changes": [
        { "area": "Review > Captain", "text": "Works like the Bench tab: one fold card per gameweek with You / AI team / Process / Hindsight bars and a verdict (good call, process miss, variance), plus a season summary.", "test": "Open Review > Captain: newest week is open, bars show four captains, a verdict line reads ok / process / variance. Check both dashboards." }
      ] },
    { "version": "1.0.0", "date": "2026-12-27", "title": "Baseline: Decision log tests and data-source resilience",
      "changes": [
        { "area": "More > Decision log", "text": "Weeks / Form / Fixtures pill tabs. Form and Fixtures replay your real squads: bench the worst, captain the best, and show the points difference.", "test": "Open Form and Fixtures: You / Rule / Difference boxes and a week table; the noise line says whether the gap is within noise." },
        { "area": "Data sources", "text": "Understat outage: the model reuses the last good cache faded by age; XGA lists fall back to ESPN and Premier League feeds; Club Elo times out quickly and falls back to its cache.", "test": "More > XGA shows the source banner. More > Intel loads without errors." },
        { "area": "Exa and watchdog", "text": "Exa searches paced under the monthly cap with a visible 'paused' note; the 99-hour false stale alarm is fixed (data_age.py).", "test": "Exa card shows 'paused ... resumes Dec 31, 7:00 PM ET'. No new 'data is stale' issue opens." },
        { "area": "Bacalhau AI team", "text": "GW18 clone now skips Free Hit weeks, so the AI copy starts from the real squad.", "test": "Bacalhau > More > AI team > Plan shows Evanilson to Calvert-Lewin with 0 hits." }
      ] }
  ]
};
