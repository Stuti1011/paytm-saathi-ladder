# Paytm Saathi Ladder

An AI money coach inside Paytm that helps a nervous first-time investor take a small first step alongside the FDs and gold they already trust, connects their daily spending to a real life goal, and stays calm with them when the market falls. Hindi and English.

> Educational prototype. Not investment advice. Transaction data is synthetic. The auto-SIP mandate is a **mock**. All projections are illustrations with stated assumptions, not forecasts.

**Team S3 Coders | Paytm Build for India AI Hackathon | Theme: Investments and Wealth**

**Status key:** `[x]` built in the current prototype, `[ ]` planned. Do not describe a planned item as finished.

---

## 1. The idea in simple words

- **The problem:** Many Indians save in FDs and gold but avoid mutual funds. The barrier is fear and confusion, not a lack of products (SEBI Investor Survey 2025: fear of loss 34%, did not understand 28%, did not know how to start 27%).
- **What Saathi does:** reads the user's consented money flow, understands their spending style, links it to a goal, starts them tiny, lets them practise and replay real market falls before risking money, and steps in at the moments that decide whether a saver becomes an investor: FD maturity, a market fall, the urge to sell.
- **One-line difference:** others help you buy a fund. Saathi helps you reach your goal and stay invested.

## 2. Golden rules for all work

### Preserve the existing project

- [x] Add features inside the existing app. Do not create a second app or dashboard.
- [x] Do not delete, rename or replace existing files, routes, functions or variables unless unavoidable.
- [x] Keep all existing endpoints working: `/api/status`, `/api/analyze`, `/api/chat`, `/api/plan`, `/api/autosip`, `/api/guard`.
- [x] Do not remove transaction analysis, profiling, the 3-rung ladder, the chatbot, the mock Auto-SIP or the panic guard.
- [x] Put new backend code in new modules. In `app.py` and `static/index.html` make only small changes (register routes, add UI sections).
- [x] Create a Git checkpoint before starting. Run `python -m pytest -q` after every task.
- [x] Work one task at a time. Do not mark a feature done just because its UI exists: the calculation, API handling, error handling and tests must work too.

### AI is required, code does the numbers

- [x] **If the AI is removed, Saathi stops.** No scripted offline mode. If the AI call fails or is blocked, show the red "Saathi cannot continue" state (reuse `AIUnavailable`).
- [x] **AI does:** reads messy text, classifies spending, judges behaviour from evidence, explains results, writes calm messages in Hindi or English.
- [x] **Code does:** every rupee amount, projection, simulation, threshold, hold rule and decision table. The AI never outputs a figure that code has not computed.
- [ ] Reuse `_ask`, `ai_text`, `safe_text`. Short prompts, `max_tokens` <= 300, cache AI and API responses in `cache/` to save tokens and calls. *(Partly: every explanation and message uses 300; the original chat uses 400 and classification needs room for a JSON array of up to 70 lines. NAV data is cached in `cache/`; AI classifications are cached **in memory only** for 30 minutes, on purpose, because they are personal financial data.)*

### Safety and compliance

- [x] Never promise or predict returns. Never name funds or stocks. Never say buy, sell or withdraw.
- [x] When the market falls, offer only options inside the fixed ladder: **Hold**, **Pause new SIP**, **Talk to a human**. Never raise a SIP without the user's tap.
- [x] Label every projection: "Illustration with assumed rates. Not a forecast." Label every replay: "Replay of real past data. Not a forecast."
- [x] Spending guidance is budgeting help, not investment advice. Whether graduated allocations need an advisory-registered partner is an **open item** to settle with the SEBI-registered partner.
- [x] Kind tone, no shaming, no fear-based alerts. The user always decides.
- [x] Never imply a goal will definitely fail. Never treat a high balance as proof of spare money.

### Consent and data

- [x] Separate, per-purpose consent: "read my transactions to find spare money", "analyse my spending", "alert me when my FD matures". One-tap withdrawal. Ask once, no repeated pop-ups. *(Unticking a consent box calls `POST /api/consent/withdraw`, which forgets the statement and its AI reading at once.)*
- [ ] If the user refuses: Saathi still works. They can type their numbers, and the replay and simulator features still run on public market data. A normal non-AI route to invest always stays available. *(Typing numbers, the simulator, goals and replays all work without consent. Open: investing itself is a mock here, so the "normal route to invest" belongs to the partner app.)*
- [ ] Collect only what is needed. No personal financial data in logs. Delete after a set period. Build to the DPDP Act standard. *(Partly: statements and classifications live in memory for 30 minutes and are never logged or written to disk; goals and alert settings are stored in `data/` until the user deletes them. A DPDP review is still open.)*

---

## 3. Already built (current prototype)

- [x] AI reads messy bank/UPI text (English, Hindi, mixed) and classifies every line
- [x] Code calculates income, spending, surplus and idle cash (AI never touches amounts)
- [x] Safety fund first: 3 months of essential spending is kept aside before any money counts as idle
- [x] Short chat that turns free-form answers into a profile (comfort 1-5, goal, years)
- [x] Goal-horizon gate: money needed within 3 years stays in FD or liquid savings (no ladder shown)
- [x] Three-rung ladder from about Rs 500 a month, with SIP caps (30% of surplus)
- [x] Step-up only on the user's tap
- [x] Mock UPI AutoPay mandate, set for the day after salary
- [x] Panic guard: market fall + behaviour signals scored by code, AI writes the calm message, offers "pause the SIP instead of selling"
- [x] Output guardrail that blocks guarantees and fund names
- [x] Hindi and English UI
- [x] 19 tests with a fake AI client, including "no AI means stop"

---

## 4. Features at a glance

| ID  | Feature                              | What it adds                                                                                            | AI does                                                              | Code does                    |
| --- | ------------------------------------ | ------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------- | ---------------------------- |
| F1  | Investment Calculator Engine         | Lump-sum and SIP maths with explicit assumptions                                                        | Explains results                                                     | All calculations             |
| F2  | Market Data Integration              | Real NAV and benchmark data, cached, timestamped                                                        | Nothing (data layer)                                                 | Fetch, cache, validate       |
| F3  | Time Machine                         | Replay a SIP through real past market falls: keep, pause, sell                                          | Writes the story in the user's rupees                                | Replay and outcomes          |
| F4  | Dynamic Scenario Graph               | Positive, neutral, negative paths that redraw instantly                                                 | Explains what changed                                                | Scenario maths               |
| F5  | Play the Dip                         | Pause at the worst point, user picks Hold / Pause / Sell                                                | Kind reaction message                                                | Outcome comparison           |
| F6  | Goal Tracker                         | Create, edit, delete goals with progress and projections                                                | Explains the gap and options                                         | Progress and projections     |
| F7  | How Much Should I Invest             | Affordable versus required monthly amount                                                               | Explains in plain words                                              | Surplus and gap maths        |
| F8  | Spending Mirror                      | Finds watches, luxury, vehicles, dining, random transfers and shows what trimming frees up for the goal | Classifies spending, names the spending style, writes the human note | Totals, freeable amount      |
| F9  | Weekly Check-in ("Saathi Sunday")    | One small action per week tied to the goal                                                              | Writes the note                                                      | Week facts                   |
| F10 | FD-Maturity Trigger                  | Appears when an FD matures with a safe split                                                            | Detects maturity from messy text, writes the offer                   | Split and caps               |
| F11 | Behaviour Profile                    | Comfort judged from real behaviour, not generic questions                                               | Judges comfort from evidence                                         | Extracts facts, clamps score |
| F12 | Practice SIP                         | No-money rehearsal. Rung 1 unlocks after staying calm                                                   | Encouraging summary                                                  | Calmness score, unlock rule  |
| F13 | Market Alerts                        | Configurable alerts on falls and threshold breaches                                                     | Explains the effect on the user                                      | Thresholds and triggers      |
| F14 | Goal-Impact Alerts                   | Tells the user when their goal projection changes and why                                               | Explains the change                                                  | Old versus new projection    |
| F15 | Calm Fall Guide + Cooling-off Screen | Calm decision help during a fall, with a full screen before panic selling                               | Writes the human message                                             | Decision table, loss figures |
| F16 | Chat with the Simulator              | Ask "what if I invest Rs 1,000?" and get answers from the same numbers as the graph                     | Understands the question, explains                                   | Provides all figures         |

---

## 5. Feature tasks

### F1. Investment Calculator Engine

**New file:** `investment_simulator.py`

- [x] Lump-sum compounding model.
- [x] SIP calculation (each contribution calculated separately or a validated formula).
- [x] Inputs: initial amount, monthly SIP, duration, assumed rate, goal (optional).
- [x] Outputs: total invested, estimated future value, profit or loss, percentage return, growth over time, goal completion percentage.
- [x] Periods: 1, 3, 6 months, 1, 2, 3, 5 years, custom.
- [x] Store the assumptions used for every projection.
- [x] Unit tests with known values (for example Rs 500 lump sum over 1 year, Rs 500 SIP over 2 years).

**Built:** `POST /api/simulator/calculate` with `initial`, `monthly_sip`, `period` (`1m` `3m` `6m` `1y` `2y` `3y` `5y` or `custom` + `months`), `annual_rate_pct` (default 8%, flagged as `rate_source: "default"`), optional `goal` and `lang`. Monthly compounding at the rate equal to the annual rate; SIP paid at the start of each month; taxes, fees and inflation left out. The calculation is pure code and works without the AI. With `"explain": true` the AI explains the result; a reply with unsafe wording or **any number the engine did not compute** is blocked, and with no AI the explanation stops (503). Tests: `tests/test_investment_simulator.py`.

### F2. Market Data Integration

**New file:** `market_data.py`

- [x] Test and choose a provider. MFAPI (`api.mfapi.in`) is used for mutual fund NAV history; AMFI remains the fallback reference for official NAV publication.
- [x] Map scheme codes to three category labels only (Low-volatility, Balanced / hybrid, Broad index fund). Fund names never reach the AI or the UI.
- [x] API keys only in environment variables, never in frontend code.
- [x] Retry, error handling and a 10-minute cache. Cache history to `cache/nav_<code>.json`.
- [x] Ship a small sample file in `sample_data/market_navs.json` as a backup if the API is slow (the AI is still required).
- [x] Show the data source and "last updated" time. Mutual fund NAVs update once per business day, so say so.
- [x] Never show random or made-up values as "live". If data is unavailable, show the last available value with its date.
- [x] Keep actual history visually distinct from hypothetical projections.

### F3. Time Machine (dip and hold simulation with real data)

**Files:** `scenario_engine.py`, route in `app.py`, new section in `static/index.html`

- [x] `POST /api/simulate`: input SIP amount, start date, scenario (`covid_2020`, `rate_hike_2022`, `custom`).
- [x] Code replays the SIP month by month and returns three lines: **Keep investing**, **Pause during the fall**, **Sell at the bottom**, plus maximum drawdown and final value for each.
- [x] AI writes a 3-sentence story in the user's own rupees using only computed numbers.
- [x] UI: SVG line chart with the three lines and marked result cards.
- [x] Label: "Replay of real past data. Not a forecast."
- [x] Tests: numbers come from code, unsafe AI text is blocked, no AI means stop.

### F4. Dynamic Scenario Graph and Engine

**Files:** `scenario_engine.py`, `static/index.html`

- [x] When the user enters Rs 500, immediately show an interactive line graph (time on X, rupees on Y) with hover details.
- [x] Show contributions, estimated value and profit or loss.
- [x] Three scenarios from explicit, documented assumptions: positive, neutral, negative.
- [x] Stress-test scenario and user-adjustable return assumptions.
- [x] Show how a market decline changes future value, how a different monthly amount changes goal completion, and how a different deadline changes the required amount.
- [x] The graph redraws instantly on input changes using plain JavaScript maths (no AI call per drag).
- [x] Historical values never change because a future assumption changed. *(The real past is drawn in its own chart from NAVs and the user's amounts only; the history route takes no rate at all, and a test sends wildly different rates and gets identical history.)*
- [x] Use historical returns to size volatility. Show maximum historical drawdowns. State "past performance does not guarantee future results".
- [x] Optional advanced: Monte Carlo range of outcomes with documented assumptions, never presented as a probability guarantee.
- [x] Beginner-friendly design: green for gain, red for loss, rounded cards, mobile responsive.

**Built:** a new **Investment simulator** section on the page (English and Hindi, light and dark, phone and desktop) and `POST /api/simulator/scenarios`. Three paths at assumed yearly rates (positive 12%, neutral 8%, negative 3%, all editable, kept in that order) plus a **stress test**: the neutral path with a one-time fall (default 30%, mid-way, both adjustable). With a goal, each path shows the goal covered and the monthly amount needed by the chosen deadline. The browser recomputes everything in `static/scenarios.js` with no network call; a test runs that file under Node and checks it matches `scenario_engine.py`. "Ask Saathi to explain this graph" calls the AI with computed numbers only (same guard as F1), and the old explanation is cleared as soon as an input changes. Tests: `tests/test_scenario_engine.py`.

**Built (real history):** **Look back with real data** (`POST /api/simulator/history`) replays the user's own amounts over the most recent months of real month-end NAVs for the chosen category, in a separate purple chart, with the volatility, the spread of real rolling returns (window = the chosen duration, at least 12 months) and the deepest real fall with its dates and recovery. **Use history as my assumptions** sets positive, neutral and negative to the 75th, 50th and 25th percentile of those real returns and the stress fall to the deepest real fall. The synthetic sample is never used as history, and a series with an unexplained one-day jump of more than 30% (a provider glitch) is refused. **Show range of outcomes** (`POST /api/simulator/range`) shades the middle 80% of 500 seeded paths around the neutral rate; monthly growth is lognormal with the chosen volatility, and volatility 0 gives exactly the neutral path. It is labelled "not a probability or a guarantee". Tests: `tests/test_history.py`.

### F5. Play the Dip (decision game)

**Files:** `scenario_engine.py`, route in `app.py`, `static/index.html`

- [x] Pause the Time Machine replay at the worst point.
- [x] User picks **Hold / Pause SIP / Sell**, then the replay continues and shows all three outcomes.
- [x] `POST /api/decision`: code computes outcomes, AI writes a kind, honest 2-sentence reaction (no blame, no promise).
- [x] Save the choice as a behaviour signal for F11.
- [x] Test: each choice returns the correct computed outcome.

### F6. Personal Goal Tracker

**New file:** `goal_tracker.py`

- [x] Goal types: vacation, vehicle, higher education, house, emergency savings, long-term wealth, custom.
- [x] Inputs: name, target amount, current savings for the goal, target date, existing monthly contribution, optional risk comfort.
- [x] Show target, current, remaining, time left, completion percentage, projected completion date and the monthly amount needed.
- [x] Progress bar plus projected growth graph with three scenarios, explained in simple words.
- [x] Create, edit and delete goals (`POST/GET/PUT/DELETE /api/goals`).
- [x] Recalculate when assumptions or market data change. *(Projections are recomputed on every read from the current assumed rates; market-data rates plug in the same way once F2 exists.)*
- [x] If a goal is large (for example a full property price), suggest a down-payment goal, more time or a higher monthly amount. Be honest: Rs 500 a month alone will not buy a property.
- [x] Do not assume equity suits every goal or horizon. Show savings-oriented alternatives as education where appropriate.
- [x] Tests: goal maths for known inputs.

**Built:** a **My goals** section on the page (English and Hindi, phone and desktop) and `GET/POST /api/goals`, `GET/PUT/DELETE /api/goals/<id>`, `POST /api/goals/<id>/explain`. Only the user's inputs are stored (`data/goals.json`, git-ignored, single user, up to 20 goals); every projection is recomputed on each read, using the rates set in the simulator. **An emergency fund, or any goal under 3 years away, is projected as savings** (FD, RD or liquid savings at an assumed 6% a year), never on market paths, matching the ladder's 3-year hold rule. Longer goals get the positive, neutral and negative paths, with neutral as the headline. A goal that is behind gets: the extra monthly amount needed, the date it would be reached at the current pace (or "not within 40 years"), a 20% down-payment goal for a house or vehicle of Rs 5 lakh or more, and an honest note when the gap is large. A low comfort score adds a gentle "start with Rung 1" note. "Ask Saathi about this goal" uses the same AI guard as F1 and F4. Tests: `tests/test_goal_tracker.py`.

### F7. How Much Should I Invest

**Files:** `goal_tracker.py`, reuse existing transaction analysis

- [x] Reuse `analyze_rows` and the existing profile. Do not build a second transaction-analysis system.
- [x] Inputs: income, expenses, existing savings, emergency savings, existing commitments, goal, time left.
- [x] Calculate monthly surplus, account for commitments, estimate an affordable contribution range and the required monthly contribution.
- [x] Show the gap between affordable and required, and say plainly when a goal looks hard in the chosen timeframe.
- [x] Never recommend investing the whole surplus. Keep the safety fund first.
- [x] `POST /api/goals/projection` and a contribution-plan endpoint. Test the maths.

**Built:** a **How much should I invest?** panel inside My goals, prefilled from the existing analysis (`analyze_rows` figures: income, spending, essential spending, account balance) or typed by hand, plus `POST /api/goals/projection` (one goal) and `POST /api/goals/contribution-plan` (all goals). Rules in code: a missing 3-month safety fund is rebuilt first (within about a year, at most half the surplus); 30% of the surplus always stays free; the affordable range for goals is what is left (bottom = half of the top). Each goal is marked Comfortable, A stretch, Hard in this time or No room yet; a hard goal gets a plain sentence with the gap and the date it would be reached at the top of the range. Emergency funds are planned first, then the nearest date. Tests: `tests/test_contribution.py`.

### F8. Spending Mirror (goal-based spending coach)

**New file:** `spend.py`. Small change to `CATS` in `app.py`.

- [x] Add finer categories to the classifier prompt: `luxury_goods` (watches, purses, jewellery), `vehicle`, `dining_out`, `gadgets`, `speculative_transfer`.
- [x] Add matching messy rows (English, Hindi, mixed) to `sample_data/transactions.csv`.
- [x] `POST /api/mirror`: code totals each discretionary category per month and over 3 months, and finds the top three.
- [x] Code works out a "freeable amount" (20-30% of the top discretionary categories, never touching essentials).
- [x] AI names the user's spending style (for example "weekend spender") from the numbers and writes a warm note: "If you trim X, you add Rs Y a month to your Z goal".
- [x] UI: spending chart and a "What if you trimmed this?" slider that feeds F6 and F7.
- [x] Separate consent for "analyse my spending". Budgeting guidance only, never buy or sell advice.
- [x] Tests: amounts from code, unsafe wording blocked, no AI means stop.

**Built:** a **Spending mirror** section and `POST /api/mirror`. The generator adds 23 lifestyle rows (watches, jewellery, dhaba and restaurant meals, bike accessories, Dream11, rummy and crypto top-ups, a Croma purchase) from a separate random stream, so every earlier sample row is unchanged. The server refuses without the "analyse my spending" consent (403). The AI reply must be two lines (`STYLE:` with no numbers, `NOTE:`) and pass the guardrail and the numbers check, or the product stops. The slider recomputes the freed amount in the browser and asks `POST /api/goals/trim-effect` (code only) how many months sooner the linked goal is reached; "Use this in How much should I invest?" passes the amount to F7. The statement is the one last analysed: its text and the AI's classification are kept **in memory only for 30 minutes** (never on disk, as they are personal financial data), so the mirror costs no second classification. Tests: `tests/test_spend.py`.

### F9. Weekly Check-in ("Saathi Sunday")

**File:** `spend.py`

- [x] `GET /api/weekly`: code builds the week's facts (spent, versus usual, goal progress).
- [x] AI writes a 3-line note with one small action ("skip one dinner order, add Rs 400 to your goal").
- [x] UI: a Saathi Sunday card. Tests: facts from code, no AI means stop.

**Built:** a **Saathi Sunday** section and `GET`/`POST /api/weekly` (same consent as the mirror). The week is the 7 days ending on the statement's last date (the data is synthetic and in the past); "spent" is everyday spending only (rent, EMIs, bills and transfers left out), compared with the average week before it. Code picks the one small action: skip one purchase of the **most frequent** lifestyle habit that week, at its typical amount rounded to Rs 50, and shows what it does to the linked goal's progress. Tests: `tests/test_spend.py`.

### F10. FD-Maturity Trigger

**Files:** classifier prompt in `app.py`, `sample_data/transactions.csv`, new route

- [x] Add category `fd_maturity` (messy text like "FD MAT", Hindi variants) and a matching sample row.
- [x] Separate consent: "alert me when my FD matures". If refused, Saathi never scans for FD credits.
- [x] `POST /api/moment`: if a maturity credit landed in the last 30 days, code computes a split (most back to FD, a small capped part to Rung 1, never above the 30% surplus cap).
- [x] AI writes the offer in the chosen language.
- [x] UI: a home-screen card "Your FD matured. What next?" shown before any chat.
- [x] Tests: AI detects the line, code computes the split, no AI means stop.

### F11. Behaviour Profile (replaces generic questions)

**New file:** `signals.py`

- [x] Code extracts facts: early FD break, gold bought after a dip, idle balance share, SIP stops.
- [x] AI turns the facts plus F5 decisions into a comfort score (1-5) with two evidence lines. Code clamps it with `clean_profile`.
- [x] Reduce the chat to one question: goal and years. Keep the hold rules.
- [x] UI: a "What Saathi noticed about you" card with the evidence lines.
- [x] Tests: score clamped, evidence uses real facts only, no AI means stop.

### F12. Practice SIP (dress rehearsal, no real money)

**Files:** `scenario_engine.py`, route in `app.py`, `static/index.html`

- [x] `POST /api/practice`: a paper SIP over a replayed 6-month window. Record one user choice per monthly NAV decline.
- [x] Code scores calmness (Hold 100, Pause 50, Sell 0). Rung 1 requires a completed score of at least 80.
- [x] AI writes a short encouraging summary from the computed score.
- [x] UI: a step-by-step dip choice, calm-streak counter and Rung 1 badge.
- [x] `/api/plan` enforces the practice unlock for this single-user, in-memory prototype.
- [x] Tests: sequential choices, unlock enforcement, invalid inputs, no AI means stop.

### F13. Market Alerts

**New file:** `market_alerts.py`

- [x] Triggers: significant fall in a chosen benchmark. *(The benchmark is the real NAV of a Nifty 50 index fund, labelled as such, since no licensed index feed is configured.)*
- [x] Triggers: significant fall in a supported fund NAV, value below a user-set threshold and new NAV data.
- [x] Configurable thresholds and cooldown (`POST /api/alerts/preferences`, `GET /api/alerts`).
- [x] AI explanations use verified backend figures, state uncertainty and do not invent causes.
- [x] Tests: threshold and cooldown behavior.

**Built:** Alert preferences and cooldowns are stored locally in ignored `data/alerts.json`. Alerts use live or stale MFAPI NAV data, never the synthetic sample. Without a verified benchmark source, benchmark alerts are explicitly unavailable rather than faked. The UI can configure a NAV decline threshold and optionally units/value threshold. **Benchmark alert:** "Alert me when the market falls" fires when the Nifty 50 index fund NAV is a chosen % below its 30-day high (default 10%), once per cooldown, never from sample data. A fall alert has an **I want to redeem** button that opens the F15 cooling-off screen. Tests: `tests/test_history.py`.

### F14. Goal-Impact Alerts

**Files:** `market_alerts.py`, `goal_tracker.py`

- [x] When changed assumptions alter a projection, identify the change, explain it, show available scenario paths and the remaining gap.
- [x] Show how different contributions or timelines change the outcome, and let the user review and update the goal.
- [x] Show previous versus current projection with timestamps.
- [x] No fear-based wording. Tests for the change detection.

**Built:** `POST /api/goals/<id>/impact` snapshots projections on request and compares them with the prior snapshot. It uses assumptions already supported by the goal engine; this is not an automatic market-NAV-to-return forecast.

### F15. Calm Fall Guide and Cooling-off Screen

**Files:** extend `/api/guard`, `market_alerts.py`, `static/index.html`

- [x] Code decision table using the market drop, years to goal and safety fund:
  - Goal 3+ years away and safety fund intact: **Hold**, with **Pause new SIP** available.
  - Goal under 18 months away: **Talk to a human**, noting the money may be needed soon.
  - No safety fund: **Talk to a human**, and rebuild the fund first.
- [x] Code computes the user's own change in rupees (existing `rung_exposure`).
- [x] A redemption attempt during a fall shows a full-screen guide, loss figure, loaded F3 replay when available, and **Pause SIP**, **Keep it**, **Ask a family member** (share link).
- [x] **Continue to redeem** remains available; this screen does not trap the user's money.
- [x] Any delay is labelled as a **mock**; no delay is imposed.
- [x] AI writes the personal explanation through the existing guard and guardrail.
- [x] Tests cover decision-table branches and AI failure/unsafe text.

### F16. Chat with the Simulator

**Files:** extend `/api/chat`, `POST /api/saathi/explain-simulation`

- [x] Simulator chat answers questions about current inputs, SIPs, periods, projection changes and market falls.
- [x] It calls the scenario calculator and only explains backend-computed numbers.
- [x] Tests: chat figures match simulator figures and no AI stops the request.

**Built:** `POST /api/saathi/explain-simulation` parses supported amount, SIP, period and fall values, recomputes F4 scenarios, then uses the existing number and safety guards.

---

## 6. UI and navigation

- [x] Add new sections inside the existing interface: **Overview, Investment Simulator, My Goals, Spending Mirror, Market Insights, Alerts**. Do not remove existing navigation. *(A sticky section bar: Overview, Investment simulator, My goals, Spending mirror, Market insights, Alerts, Time Machine, Saathi Sunday.)*
- [x] Clean, light, Groww-inspired simplicity (inspiration only, no copying of branding). White or very light background, rounded cards, simple type.
- [x] Green for gains, red for losses, neutral colours for information.
- [x] Mobile and desktop responsive. Minimal animation.
- [x] Reusable components: amount input, duration selector, dynamic graph, scenario cards, goal form, goal progress, market movement indicator, alert panel, AI explanation panel, cooling-off screen. *(Plain HTML with shared CSS classes and helper functions, no framework.)*
- [x] Every screen shows its disclaimer: "AI-generated, not investment advice".

---

## 7. Architecture

### New modules (follow the repo's convention if different)

`market_data.py` | `investment_simulator.py` | `scenario_engine.py` | `goal_tracker.py` | `spend.py` | `signals.py` | `market_alerts.py`

### Existing endpoints (keep unchanged)

`/api/status` | `/api/analyze` | `/api/chat` | `/api/plan` | `/api/autosip` | `/api/guard`

### New endpoints (adapt names to the repo's style)

| Endpoint                                               | Purpose                                      |
| ------------------------------------------------------ | -------------------------------------------- |
| `GET /api/market-data`, `GET /api/market-data/history` | Latest and historical NAV or index data      |
| `POST /api/simulator/calculate`                        | Lump-sum and SIP projection                  |
| `POST /api/simulator/scenarios`                        | Positive, neutral, negative and stress paths |
| `POST /api/simulate`                                   | Time Machine replay                          |
| `POST /api/decision`                                   | Play the Dip outcome                         |
| `POST /api/practice`                                   | Practice SIP                                 |
| `POST/GET /api/goals`, `PUT/DELETE /api/goals/<id>`    | Goal tracker                                 |
| `POST /api/goals/projection`                           | Goal projection and contribution plan        |
| `POST /api/mirror`                                     | Spending Mirror                              |
| `GET /api/weekly`                                      | Weekly check-in                              |
| `POST /api/moment`                                     | FD-maturity offer                            |
| `GET /api/alerts`, `POST /api/alerts/preferences`      | Alerts                                       |
| `POST /api/saathi/explain-simulation`                  | AI explanation of simulator results          |

---

## 8. Run it

```bash
pip install -r requirements.txt
cp .env.example .env          # fill in your keys, never commit .env
python app.py                 # open http://localhost:5000
```

### Environment variables

The existing code uses an OpenAI-compatible client, so **Groq or any other compatible provider works through `OPENAI_BASE_URL`** (for example `https://api.groq.com/openai/v1`). Keep these names so existing code is not broken.

```env
OPENAI_API_KEY=
OPENAI_BASE_URL=
OPENAI_MODEL=gpt-4o-mini
MARKET_DATA_PROVIDER=
MARKET_DATA_API_KEY=
```

- [x] Add the two `MARKET_DATA_*` variables to `.env.example`.
- [x] Never hardcode keys. Never expose keys in frontend JavaScript.

---

## 9. Testing checklist

### Existing functionality still works

- [x] Homepage loads
- [x] Transaction analysis, profiling, chatbot
- [x] Investment ladder and mock Auto-SIP
- [x] Panic guard
- [x] All existing API routes
- [x] All 19 existing tests pass

### New functionality

- [x] Rs 500 lump sum and monthly SIP calculations
- [x] Different durations
- [x] Positive, neutral, negative and stress scenarios
- [x] Historical data processed correctly, latest NAV fetched
- [x] API failure handled, and missing data never creates fake "live" values
- [x] Graph updates when inputs change
- [x] Goal and contribution-planning calculations
- [x] Spending Mirror totals and freeable amount
- [x] FD-maturity detection and split
- [x] Alerts fire at the correct thresholds and not too often
- [x] Goal-impact alerts
- [x] Decision table branches in the Calm Fall Guide
- [x] AI messages use only backend-computed numbers
- [x] Every new AI feature has a "no AI means it stops" test
- [x] Unsafe AI text (guarantees, fund names, buy/sell) is blocked
- [x] Mobile layout

---

## 10. Build order

Work in phases. After each phase: run tests, confirm existing features, list files changed.

- [x] **Phase 1:** inspect the repo, run the app and tests, Git checkpoint, write the plan
- [x] **Phase 2:** F1 calculator engine
- [x] **Phase 3:** F2 market data
- [x] **Phase 4:** F3 Time Machine, F4 graph, F5 Play the Dip
- [x] **Phase 5:** F6 goal tracker, F7 contribution planner
- [x] **Phase 6:** F8 Spending Mirror, F9 weekly check-in
- [x] **Phase 7:** F10 FD trigger, F11 behaviour profile, F12 Practice SIP
- [x] **Phase 8:** F13, F14, F15 alerts and Calm Fall Guide, F16 chat with the simulator
- [ ] **Phase 9:** integration, regression tests, mobile check, README and demo script update, backup video *(Integration, regression tests, mobile check and README done; the demo script update and the backup video are for the team.)*

**If time is short, build only:** F3 Time Machine, F5 Play the Dip, F6 Goal Tracker, F8 Spending Mirror, F15 Cooling-off Screen, plus the README and demo update.

---

## 11. Acceptance journey

- [x] User opens Saathi and all existing features still work.
- [x] User gives consent and Saathi shows their spending mirror and spare money.
- [x] User sees that trimming a habit adds Rs X a month to their goal.
- [x] User opens the simulator, enters Rs 500, picks one or two years, and sees positive, neutral and negative paths.
- [x] User creates a goal and sees the monthly amount needed versus what they can afford.
- [x] User runs the Time Machine through a real past fall and plays the dip.
- [x] A market fall triggers a calm alert, then the cooling-off screen if the user taps Redeem.
- [x] Saathi explains the effect on the investment and the goal, in English or Hindi.
- [x] Every number comes from verified data and deterministic code. The AI only explains.

---

## 12. Known mocks, limits and open items

- Transaction data is **synthetic**. The auto-SIP mandate is a **mock**.
- The live AI has not yet been run end to end with a real key. Do this before any demo, and keep a recorded backup video.
- Market data comes from **MFAPI** (public mutual-fund NAVs, checked 2026-12-20). Mutual fund NAVs update once a day. The three categories map to Direct Plan Growth schemes (a liquid fund, a balanced-advantage fund and a Nifty 50 index fund); the earlier codes pointed to an IDCW debt plan, an ELSS and an active large & midcap fund, which gave wrong history. The "market benchmark" is the Nifty 50 index fund's NAV, not the index itself.
- The cooling-off delay on redemption is a **mock** until a SEBI-registered partner approves it.
- All projections use stated assumptions and are not forecasts.
- Open for the partner and legal teams: advisory-registration category, revenue model (direct plans pay no commission), DPDP consent wording, UPI AutoPay fee rules, and any new SEBI or RBI AI guidelines.
- Related Paytm work to acknowledge in the pitch: Paytm Money's **AArohi** (consented data, tiny first steps for women receiving scheme payments). Saathi extends the idea to FD and gold savers and adds spending coaching, replay simulation and calm-during-a-fall support.

## 13. Files

`app.py` backend | `static/index.html` UI | `sample_data/` synthetic statements and generator | `tests/test_app.py` | `DEMO_SCRIPT.md` demo | new modules listed in section 7
