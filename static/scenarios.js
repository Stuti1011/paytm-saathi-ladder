/* F4 scenario maths in plain JavaScript, so the graph redraws instantly with no network or AI call.
   It mirrors scenario_engine.py + investment_simulator.py exactly (same model, same rules);
   tests/test_scenario_engine.py runs this file under Node and checks the numbers match the Python engine.
   Model: monthly compounding at the rate equal to the assumed annual rate, SIP paid at the start of each
   month, no taxes, fees or inflation. Rates are assumptions for illustration, not forecasts. */
(function (root) {
  "use strict";
  const KEYS = ["positive", "neutral", "negative"];
  const DEFAULT_RATES = { positive: 12, neutral: 8, negative: 3 };
  const DEFAULT_FALL_PCT = 30, MAX_FALL_PCT = 90, RATE_MIN = -50, RATE_MAX = 30, MAX_MONTHS = 480, MAX_AMOUNT = 1e9;

  const monthlyRate = r => Math.pow(1 + r / 100, 1 / 12) - 1;
  const money = x => Math.round(x * 100) / 100;
  const round = (x, d) => Math.round(x * 10 ** d) / 10 ** d;
  const lumpSumValue = (a, r, months) => a * Math.pow(1 + r / 100, months / 12);
  const defaultFallMonth = months => Math.max(1, Math.ceil(months / 2));

  function sipValue(p, r, months) {
    const i = monthlyRate(r);
    return i === 0 ? p * months : p * (Math.pow(1 + i, months) - 1) / i * (1 + i);
  }

  function requiredMonthly(goal, initial, months, r) {
    const need = goal - lumpSumValue(initial, r, months);
    return need <= 0 ? 0 : Math.ceil(need / sipValue(1, r, months) - 1e-9);
  }

  /* One path, month by month: instalment at the start of the month, then growth, then any one-time fall. */
  function path(initial, monthly, months, rate, shock) {
    const i = monthlyRate(rate);
    let v = initial, inv = initial;
    const values = [v], invested = [inv];
    for (let m = 1; m <= months; m++) {
      v += monthly; inv += monthly; v *= 1 + i;
      if (shock && m === shock.month) v *= 1 - shock.pct / 100;
      values.push(v); invested.push(inv);
    }
    return { values, invested };
  }

  /* Same checks as the server; returns an error message or null. */
  function validate(x) {
    const num = v => typeof v === "number" && isFinite(v);
    if (![x.initial, x.monthly_sip, x.months].every(num)) return "Enter numbers only.";
    if (x.initial < 0 || x.initial > MAX_AMOUNT || x.monthly_sip < 0 || x.monthly_sip > MAX_AMOUNT) return "Amounts must be 0 or more.";
    if (x.initial === 0 && x.monthly_sip === 0) return "Enter a lump sum, a monthly SIP, or both.";
    if (!Number.isInteger(x.months) || x.months < 1 || x.months > MAX_MONTHS) return "Duration must be 1 to " + MAX_MONTHS + " months.";
    if (x.goal != null && !(num(x.goal) && x.goal > 0 && x.goal <= MAX_AMOUNT)) return "Goal must be above 0.";
    const r = x.rates;
    for (const k of KEYS) if (!num(r[k]) || r[k] < RATE_MIN || r[k] > RATE_MAX) return "Rates must be between " + RATE_MIN + "% and " + RATE_MAX + "%.";
    if (!(r.negative <= r.neutral && r.neutral <= r.positive)) return "Keep the rates in order: negative, then neutral, then positive.";
    if (!num(x.fall_pct) || x.fall_pct < 0 || x.fall_pct > MAX_FALL_PCT) return "The stress fall must be 0 to " + MAX_FALL_PCT + "%.";
    if (!Number.isInteger(x.fall_month) || x.fall_month < 1 || x.fall_month > x.months) return "The stress month must be within the duration.";
    return null;
  }

  function summary(p, rate, goal) {
    const v = p.values[p.values.length - 1], inv = p.invested[p.invested.length - 1], profit = v - inv;
    const s = { annual_rate_pct: rate, future_value: money(v), profit: money(profit),
                return_pct: inv ? round(profit / inv * 100, 2) : 0, goal: null, values: p.values.map(money) };
    if (goal) s.goal = { target: money(goal), completion_pct: round(v / goal * 100, 1), reached: v >= goal, gap: money(Math.max(0, goal - v)) };
    return s;
  }

  /* x: {initial, monthly_sip, months, goal|null, rates:{positive,neutral,negative}, fall_pct, fall_month} */
  function scenarios(x) {
    const out = {};
    let base = null;
    for (const k of KEYS) {
      const p = path(x.initial, x.monthly_sip, x.months, x.rates[k]);
      out[k] = summary(p, x.rates[k], x.goal);
      if (x.goal) out[k].required_monthly = requiredMonthly(x.goal, x.initial, x.months, x.rates[k]);
      if (k === "neutral") base = p;
    }
    const s = path(x.initial, x.monthly_sip, x.months, x.rates.neutral, { month: x.fall_month, pct: x.fall_pct });
    out.stress = Object.assign(summary(s, x.rates.neutral, x.goal),
      { fall_pct: x.fall_pct, fall_month: x.fall_month,
        effect: money(s.values[s.values.length - 1] - base.values[base.values.length - 1]) });
    return { total_invested: money(base.invested[base.invested.length - 1]), contributions: base.invested.map(money), scenarios: out };
  }

  const api = { KEYS, DEFAULT_RATES, DEFAULT_FALL_PCT, MAX_FALL_PCT, defaultFallMonth, requiredMonthly, validate, scenarios };
  root.SaathiSim = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
