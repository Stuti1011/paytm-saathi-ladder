# Paytm Saathi Ladder (prototype)

An AI guide inside Paytm that helps a first-time investor take a small first step, alongside the FDs and gold they already trust. It finds their spare money from consented transactions, asks two real-life questions, builds a three-rung ladder starting from about Rs 500 a month, and stays beside them when the market falls ("pause the SIP instead of selling"). Hindi and English.

> Educational prototype. Not investment advice. Transaction data is synthetic. The auto-SIP mandate is a **mock**. Dip numbers are illustrative.

## The AI is required

**If the AI is removed, Saathi stops working.** There is no scripted offline mode. Without `OPENAI_API_KEY` or `OPENAI_BASE_URL` (or if the AI call fails or its answer is blocked) the app shows a red banner and refuses to continue.

| The AI does | Code (rules) does |
|---|---|
| Reads messy bank/UPI text (English, Hindi, mixed) and classifies every line | All arithmetic: income, spending, surplus, idle cash. The AI never touches amounts |
| Runs the chat and turns free-form answers into a profile | Decides which categories are essential, validates and clamps the profile |
| Writes the explanation and the panic-guard message | Ladder sizing and SIP caps, hold rules, panic-signal scoring |
| | Blocks unsafe AI text (guarantees, fund names) before the user sees it |

Safety rules in code:

- Safety fund first: **3 months of essential spending** is kept aside. Only money beyond it counts as idle. If there is none, Saathi says to build the safety fund first.
- Goal-horizon gate: money needed within **3 years** stays in an FD or liquid savings. No ladder is shown.
- The AI cannot name funds, promise returns, or say buy/sell. Unsafe text is rejected and the product stops rather than show it.
- A rung step-up always needs the user's tap. Nothing rises automatically.

## Run it

```bash
pip install -r requirements.txt
export OPENAI_API_KEY=sk-...             # required (or use a free OpenAI-compatible provider below)
python app.py                            # open http://localhost:5000
```

You can also point `OPENAI_BASE_URL` and `OPENAI_MODEL` at any OpenAI-compatible free endpoint (such as Groq, Google Gemini's OpenAI compatibility endpoint, OpenRouter `:free` models, or local Ollama at `http://localhost:11434/v1`).

Use the sample statement, or upload a CSV with columns `date,description,amount,balance`. Regenerate the synthetic sample with `python sample_data/generate_sample.py` (`transactions.csv` is the messy default; `transactions_clean.csv` is the plain version).

## Test it

```bash
pip install pytest && python -m pytest -q
```

The 19 tests use a **fake OpenAI client**, so they check the logic (arithmetic by code, validation, guardrails, holds, and that the product stops with no AI). They do **not** call the live model.

## Before the demo (not yet done)

- [ ] Run the app once with a real `OPENAI_API_KEY` (or free OpenAI-compatible endpoint). Live AI was never run during development because no key was available. Check that the "What Saathi understood" table, the chat, and the guard message look right in both languages.
- [ ] Check the venue network works. With no AI, the demo cannot run. Keep a recorded backup video.

## Endpoints

`/api/status` (is AI connected) | `/api/analyze` (AI classifies, code adds up, AI explains) | `/api/chat` (AI) | `/api/plan` (rules) | `/api/autosip` (mock mandate) | `/api/guard` (rules score the panic signals, AI writes the message).

## Files

`app.py` backend | `static/index.html` UI | `sample_data/` synthetic statements and generator | `tests/test_app.py` | `DEMO_SCRIPT.md` 3-minute demo.
