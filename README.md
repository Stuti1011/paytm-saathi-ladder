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

- [ ] Add features inside the existing app. Do not create a second app or dashboard.
- [ ] Do not delete, rename or replace existing files, routes, functions or variables unless unavoidable.
- [ ] Keep all existing endpoints working: `/api/status`, `/api/analyze`, `/api/chat`, `/api/plan`, `/api/autosip`, `/api/guard`.
- [ ] Do not remove transaction analysis, profiling, the 3-rung ladder, the chatbot, the mock Auto-SIP or the panic guard.
- [ ] Put new backend code in new modules. In `app.py` and `static/index.html` make only small changes (register routes, add UI sections).
- [ ] Create a Git checkpoint before starting. Run `python -m pytest -q` after every task.
- [ ] Work one task at a time. Do not mark a feature done just because its UI exists: the calculation, API handling, error handling and tests must work too.

### AI is required, code does the numbers

- [ ] **If the AI is removed, Saathi stops.** No scripted offline mode. If the AI call fails or is blocked, show the red "Saathi cannot continue" state (reuse `AIUnavailable`).
- [ ] **AI does:** reads messy text, classifies spending, judges behaviour from evidence, explains results, writes calm messages in Hindi or English.
- [ ] **Code does:** every rupee amount, projection, simulation, threshold, hold rule and decision table. The AI never outputs a figure that code has not computed.
- [ ] Reuse `_ask`, `ai_text`, `safe_text`. Short prompts, `max_tokens` <= 300, cache AI and API responses in `cache/` to save tokens and calls.

### Safety and compliance

- [ ] Never promise or predict returns. Never name funds or stocks. Never say buy, sell or withdraw.
- [ ] When the market falls, offer only options inside the fixed ladder: **Hold**, **Pause new SIP**, **Talk to a human**. Never raise a SIP without the user's tap.
- [ ] Label every projection: "Illustration with assumed rates. Not a forecast." Label every replay: "Replay of real past data. Not a forecast."
- [ ] Spending guidance is budgeting help, not investment advice. Whether graduated allocations need an advisory-registered partner is an **open item** to settle with the SEBI-registered partner.
- [ ] Kind tone, no shaming, no fear-based alerts. The user always decides.
- [ ] Never imply a goal will definitely fail. Never treat a high balance as proof of spare money.

### Consent and data

- [ ] Separate, per-purpose consent: "read my transactions to find spare money", "analyse my spending", "alert me when my FD matures". One-tap withdrawal. Ask once, no repeated pop-ups.
- [ ] If the user refuses: Saathi still works. They can type their numbers, and the replay and simulator features still run on public market data. A normal non-AI route to invest always stays available.
- [ ] Collect only what is needed. No personal financial data in logs. Delete after a set period. Build to the DPDP Act standard.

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

- [ ] Lump-sum compounding model.
- [ ] SIP calculation (each contribution calculated separately or a validated formula).
- [ ] Inputs: initial amount, monthly SIP, duration, assumed rate, goal (optional).
- [ ] Outputs: total invested, estimated future value, profit or loss, percentage return, growth over time, goal completion percentage.
- [ ] Periods: 1, 3, 6 months, 1, 2, 3, 5 years, custom.
- [ ] Store the assumptions used for every projection.
- [ ] Unit tests with known values (for example Rs 500 lump sum over 1 year, Rs 500 SIP over 2 years).

### F2. Market Data Integration

**New file:** `market_data.py`

- [ ] Test and choose a provider. Candidates: MFAPI (`api.mfapi.in`) or AMFI NAV data for mutual fund NAVs and history; a free index source for the benchmark (for example Twelve Data, Alpha Vantage or `yfinance` for NIFTY). **Verify access, limits and licence terms yourself before relying on any provider.**
- [ ] Map scheme codes to three category labels only (Low-volatility, Balanced / hybrid, Broad index fund). Fund names never reach the AI or the UI.
- [ ] API keys only in environment variables, never in frontend code.
- [ ] Retry, error handling and a 10-minute cache. Cache history to `cache/nav_<code>.json`.
- [ ] Ship a small sample file in `sample_data/` as a backup if the API is slow (the AI is still required).
- [ ] Show the data source and "last updated" time. Mutual fund NAVs update once per business day, so say so.
- [ ] Never show random or made-up values as "live". If data is unavailable, show the last available value with its date.
- [ ] Keep actual history visually distinct from hypothetical projections.

### F3. Time Machine (dip and hold simulation with real data)

**Files:** `scenario_engine.py`, route in `app.py`, new section in `static/index.html`

- [ ] `POST /api/simulate`: input SIP amount, start date, scenario (`covid_2020`, `rate_hike_2022`, `custom`).
- [ ] Code replays the SIP month by month and returns three lines: **Keep investing**, **Pause during the fall**, **Sell at the bottom**, plus maximum drawdown and final value for each.
- [ ] AI writes a 3-sentence story in the user's own rupees using only computed numbers.
- [ ] UI: SVG line chart with the three lines, a draggable date slider and a marked "dip" point.
- [ ] Label: "Replay of real past data. Not a forecast."
- [ ] Tests: numbers come from code, unsafe AI text is blocked, no AI means stop.

### F4. Dynamic Scenario Graph and Engine

**Files:** `scenario_engine.py`, `static/index.html`

- [ ] When the user enters Rs 500, immediately show an interactive line graph (time on X, rupees on Y) with hover details.
- [ ] Show contributions, estimated value and profit or loss.
- [ ] Three scenarios from explicit, documented assumptions: positive, neutral, negative.
- [ ] Stress-test scenario and user-adjustable return assumptions.
- [ ] Show how a market decline changes future value, how a different monthly amount changes goal completion, and how a different deadline changes the required amount.
- [ ] The graph redraws instantly on input changes using plain JavaScript maths (no AI call per drag).
- [ ] Historical values never change because a future assumption changed.
- [ ] Use historical returns to size volatility. Show maximum historical drawdowns. State "past performance does not guarantee future results".
- [ ] Optional advanced: Monte Carlo range of outcomes with documented assumptions, never presented as a probability guarantee.
- [ ] Beginner-friendly design: green for gain, red for loss, rounded cards, mobile responsive.

### F5. Play the Dip (decision game)

**Files:** `scenario_engine.py`, route in `app.py`, `static/index.html`

- [ ] Pause the Time Machine replay at the worst point.
- [ ] User picks **Hold / Pause SIP / Sell**, then the replay continues and shows all three outcomes.
- [ ] `POST /api/decision`: code computes outcomes, AI writes a kind, honest 2-sentence reaction (no blame, no promise).
- [ ] Save the choice as a behaviour signal for F11.
- [ ] Test: each choice returns the correct computed outcome.

### F6. Personal Goal Tracker

**New file:** `goal_tracker.py`

- [ ] Goal types: vacation, vehicle, higher education, house, emergency savings, long-term wealth, custom.
- [ ] Inputs: name, target amount, current savings for the goal, target date, existing monthly contribution, optional risk comfort.
- [ ] Show target, current, remaining, time left, completion percentage, projected completion date and the monthly amount needed.
- [ ] Progress bar plus projected growth graph with three scenarios, explained in simple words.
- [ ] Create, edit and delete goals (`POST/GET/PUT/DELETE /api/goals`).
- [ ] Recalculate when assumptions or market data change.
- [ ] If a goal is large (for example a full property price), suggest a down-payment goal, more time or a higher monthly amount. Be honest: Rs 500 a month alone will not buy a property.
- [ ] Do not assume equity suits every goal or horizon. Show savings-oriented alternatives as education where appropriate.
- [ ] Tests: goal maths for known inputs.

### F7. How Much Should I Invest

**Files:** `goal_tracker.py`, reuse existing transaction analysis

- [ ] Reuse `analyze_rows` and the existing profile. Do not build a second transaction-analysis system.
- [ ] Inputs: income, expenses, existing savings, emergency savings, existing commitments, goal, time left.
- [ ] Calculate monthly surplus, account for commitments, estimate an affordable contribution range and the required monthly contribution.
- [ ] Show the gap between affordable and required, and say plainly when a goal looks hard in the chosen timeframe.
- [ ] Never recommend investing the whole surplus. Keep the safety fund first.
- [ ] `POST /api/goals/projection` and a contribution-plan endpoint. Test the maths.

### F8. Spending Mirror (goal-based spending coach)

**New file:** `spend.py`. Small change to `CATS` in `app.py`.

- [ ] Add finer categories to the classifier prompt: `luxury_goods` (watches, purses, jewellery), `vehicle`, `dining_out`, `gadgets`, `speculative_transfer`.
- [ ] Add matching messy rows (English, Hindi, mixed) to `sample_data/transactions.csv`.
- [ ] `POST /api/mirror`: code totals each discretionary category per month and over 3 months, and finds the top three.
- [ ] Code works out a "freeable amount" (20-30% of the top discretionary categories, never touching essentials).
- [ ] AI names the user's spending style (for example "weekend spender") from the numbers and writes a warm note: "If you trim X, you add Rs Y a month to your Z goal".
- [ ] UI: spending chart and a "What if you trimmed this?" slider that feeds F6 and F7.
- [ ] Separate consent for "analyse my spending". Budgeting guidance only, never buy or sell advice.
- [ ] Tests: amounts from code, unsafe wording blocked, no AI means stop.

### F9. Weekly Check-in ("Saathi Sunday")

**File:** `spend.py`

- [ ] `GET /api/weekly`: code builds the week's facts (spent, versus usual, goal progress).
- [ ] AI writes a 3-line note with one small action ("skip one dinner order, add Rs 400 to your goal").
- [ ] UI: a Saathi Sunday card. Tests: facts from code, no AI means stop.

### F10. FD-Maturity Trigger

**Files:** classifier prompt in `app.py`, `sample_data/transactions.csv`, new route

- [ ] Add category `fd_maturity` (messy text like "FD MAT", Hindi variants) and a matching sample row.
- [ ] Separate consent: "alert me when my FD matures". If refused, Saathi never scans for FD credits.
- [ ] `POST /api/moment`: if a maturity credit landed in the last 30 days, code computes a split (most back to FD, a small capped part to Rung 1, never above the 30% surplus cap).
- [ ] AI writes the offer in the chosen language.
- [ ] UI: a home-screen card "Your FD matured. What next?" shown before any chat.
- [ ] Tests: AI detects the line, code computes the split, no AI means stop.

### F11. Behaviour Profile (replaces generic questions)

**New file:** `signals.py`

- [ ] Code extracts facts: early FD break, gold bought after a dip, idle balance share, SIP stops.
- [ ] AI turns the facts plus F5 decisions into a comfort score (1-5) with two evidence lines. Code clamps it with `clean_profile`.
- [ ] Reduce the chat to one question: goal and years. Keep the hold rules.
- [ ] UI: a "What Saathi noticed about you" card with the evidence lines.
- [ ] Tests: score clamped, evidence uses real facts only, no AI means stop.

### F12. Practice SIP (dress rehearsal, no real money)

**Files:** `scenario_engine.py`, route in `app.py`, `static/index.html`

- [ ] `POST /api/practice`: a paper SIP over a replayed 6-month window. Record the user's decision at each dip.
- [ ] Code scores calmness (held versus sold). Rung 1 unlocks only after the practice.
- [ ] AI writes a short encouraging summary from the computed score.
- [ ] UI: a "Calm streak" counter and a badge when Rung 1 unlocks.
- [ ] Tests: unlock logic, no AI means stop.

### F13. Market Alerts

**New file:** `market_alerts.py`

- [ ] Triggers: significant fall in the chosen benchmark, significant fall in a fund's NAV, value below a user-set threshold, important change in conditions, new data enabling an updated projection.
- [ ] Configurable thresholds, limited notification frequency (`POST /api/alerts/preferences`, `GET /api/alerts`).
- [ ] AI explanation uses only verified backend data. It explains the effect on the user's investment and the difference between temporary volatility and permanent loss. It states uncertainty clearly. It does not invent news or reasons for the move. If a verified news source is not available, it says the cause is not known.
- [ ] Example tone: "Your investment value is down 8% from its reference value. Here is what that means for your goal. Your scenarios are updated."
- [ ] Tests: alerts fire at the right thresholds and not more often than allowed.

### F14. Goal-Impact Alerts

**Files:** `market_alerts.py`, `goal_tracker.py`

- [ ] When new data changes a projection (for example Rs 85,000 to Rs 79,000 against a Rs 1,00,000 goal), identify the change, explain why, show the three scenarios and the remaining gap.
- [ ] Show how different contributions or timelines change the outcome, and let the user review and update the goal.
- [ ] Show the previous versus current projection with timestamps.
- [ ] No fear-based wording. Tests for the change detection.

### F15. Calm Fall Guide and Cooling-off Screen

**Files:** extend `/api/guard`, `market_alerts.py`, `static/index.html`

- [ ] Code decision table using the market drop, years to goal and safety fund:
  - Goal 3+ years away and safety fund intact: **Hold**, with **Pause new SIP** available.
  - Goal under 18 months away: **Talk to a human**, noting the money may be needed soon.
  - No safety fund: **Talk to a human**, and rebuild the fund first.
- [ ] Code computes the user's own change in rupees (existing `rung_exposure`).
- [ ] When the user taps Redeem during a fall, show a full screen with: their own loss figure, the F3 replay line "what happened after a similar fall", and buttons **Pause SIP**, **Keep it**, **Ask a family member** (share link).
- [ ] A **Continue to redeem** option always remains. The screen informs and pauses, it never traps the user's money.
- [ ] Any delay before the final tap is a **mock** until the SEBI-registered partner approves it. Label it on screen.
- [ ] AI writes the personal explanation through the existing guard and guardrail.
- [ ] Tests: every branch of the decision table, unsafe text blocked, no AI means stop.

### F16. Chat with the Simulator

**Files:** extend `/api/chat`, `POST /api/saathi/explain-simulation`

- [ ] The existing chatbot can answer: "If I invest Rs 500 today, what could happen in one year?", "What if I invest Rs 1,000 a month?", "Why did my projection drop?", "What if the market falls 10%?", "How much more to reach my goal?", "Explain my graph in Hindi."
- [ ] The chat calls the calculation functions and quotes the same numbers shown on the graph. The AI never generates its own figures.
- [ ] Tests: chat figures match simulator figures.

---

## 6. UI and navigation

- [ ] Add new sections inside the existing interface: **Overview, Investment Simulator, My Goals, Spending Mirror, Market Insights, Alerts**. Do not remove existing navigation.
- [ ] Clean, light, Groww-inspired simplicity (inspiration only, no copying of branding). White or very light background, rounded cards, simple type.
- [ ] Green for gains, red for losses, neutral colours for information.
- [ ] Mobile and desktop responsive. Minimal animation.
- [ ] Reusable components: amount input, duration selector, dynamic graph, scenario cards, goal form, goal progress, market movement indicator, alert panel, AI explanation panel, cooling-off screen.
- [ ] Every screen shows its disclaimer: "AI-generated, not investment advice".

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

- [ ] Add the two `MARKET_DATA_*` variables to `.env.example`.
- [ ] Never hardcode keys. Never expose keys in frontend JavaScript.

---

## 9. Testing checklist

### Existing functionality still works

- [ ] Homepage loads
- [ ] Transaction analysis, profiling, chatbot
- [ ] Investment ladder and mock Auto-SIP
- [ ] Panic guard
- [ ] All existing API routes
- [ ] All 19 existing tests pass

### New functionality

- [ ] Rs 500 lump sum and monthly SIP calculations
- [ ] Different durations
- [ ] Positive, neutral, negative and stress scenarios
- [ ] Historical data processed correctly, latest NAV fetched
- [ ] API failure handled, and missing data never creates fake "live" values
- [ ] Graph updates when inputs change
- [ ] Goal and contribution-planning calculations
- [ ] Spending Mirror totals and freeable amount
- [ ] FD-maturity detection and split
- [ ] Alerts fire at the correct thresholds and not too often
- [ ] Goal-impact alerts
- [ ] Decision table branches in the Calm Fall Guide
- [ ] AI messages use only backend-computed numbers
- [ ] Every new AI feature has a "no AI means it stops" test
- [ ] Unsafe AI text (guarantees, fund names, buy/sell) is blocked
- [ ] Mobile layout

---

## 10. Build order

Work in phases. After each phase: run tests, confirm existing features, list files changed.

- [ ] **Phase 1:** inspect the repo, run the app and tests, Git checkpoint, write the plan
- [ ] **Phase 2:** F1 calculator engine
- [ ] **Phase 3:** F2 market data
- [ ] **Phase 4:** F3 Time Machine, F4 graph, F5 Play the Dip
- [ ] **Phase 5:** F6 goal tracker, F7 contribution planner
- [ ] **Phase 6:** F8 Spending Mirror, F9 weekly check-in
- [ ] **Phase 7:** F10 FD trigger, F11 behaviour profile, F12 Practice SIP
- [ ] **Phase 8:** F13, F14, F15 alerts and Calm Fall Guide, F16 chat with the simulator
- [ ] **Phase 9:** integration, regression tests, mobile check, README and demo script update, backup video

**If time is short, build only:** F3 Time Machine, F5 Play the Dip, F6 Goal Tracker, F8 Spending Mirror, F15 Cooling-off Screen, plus the README and demo update.

---

## 11. Acceptance journey

- [ ] User opens Saathi and all existing features still work.
- [ ] User gives consent and Saathi shows their spending mirror and spare money.
- [ ] User sees that trimming a habit adds Rs X a month to their goal.
- [ ] User opens the simulator, enters Rs 500, picks one or two years, and sees positive, neutral and negative paths.
- [ ] User creates a goal and sees the monthly amount needed versus what they can afford.
- [ ] User runs the Time Machine through a real past fall and plays the dip.
- [ ] A market fall triggers a calm alert, then the cooling-off screen if the user taps Redeem.
- [ ] Saathi explains the effect on the investment and the goal, in English or Hindi.
- [ ] Every number comes from verified data and deterministic code. The AI only explains.

---

## 12. Known mocks, limits and open items

- Transaction data is **synthetic**. The auto-SIP mandate is a **mock**.
- The live AI has not yet been run end to end with a real key. Do this before any demo, and keep a recorded backup video.
- Market data provider is **not yet chosen or verified**. Mutual fund NAVs update once a day.
- The cooling-off delay on redemption is a **mock** until a SEBI-registered partner approves it.
- All projections use stated assumptions and are not forecasts.
- Open for the partner and legal teams: advisory-registration category, revenue model (direct plans pay no commission), DPDP consent wording, UPI AutoPay fee rules, and any new SEBI or RBI AI guidelines.
- Related Paytm work to acknowledge in the pitch: Paytm Money's **AArohi** (consented data, tiny first steps for women receiving scheme payments). Saathi extends the idea to FD and gold savers and adds spending coaching, replay simulation and calm-during-a-fall support.

## 13. Files

`app.py` backend | `static/index.html` UI | `sample_data/` synthetic statements and generator | `tests/test_app.py` | `DEMO_SCRIPT.md` demo | new modules listed in section 7
