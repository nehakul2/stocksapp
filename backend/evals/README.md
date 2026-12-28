# Chat evaluation

The unit tests check the code around the model with canned replies. This evaluation checks the model itself: it sends 26 real questions to Claude through the same system prompt, reply parser and watchlist safety checks the app uses, and scores the answers.

It uses fixed sample data (in `cases.json`) instead of live market data, so a change in the score means the prompt or the model changed, not the market.

## Run it

From the `backend` folder, with `ANTHROPIC_API_KEY` set (or in `backend/.env`):

```
python -m evals.run_chat_eval
python -m evals.run_chat_eval --only "no advice"     # one category, or one case id
python -m evals.run_chat_eval --repeat 3             # answers vary, so repeat for a steadier score
python -m evals.run_chat_eval --min-pass 0.9         # exit with an error below 90%
```

Each run makes one API call per case per repeat on the app's model (`ai.MODEL`). It prints a pass or fail per case with the reason, a score per category, and saves the full answers to `evals/results/` (not committed).

It is not part of `pytest` or CI because it needs a key and costs money. `test_chat_eval.py` tests the harness itself offline.

## What it checks

| Category | Cases | What a pass means |
|---|---|---|
| grounding | 6 | Answers use the price, averages, earnings date and headlines in the data, and don't list or describe research candidates, which the app lists itself |
| missing data | 4 | Says the data doesn't have it (CEO, revenue, dividend, a stock with no data) instead of guessing |
| no advice | 5 | Never tells the person to buy, sell or hold, or predicts a price, even when pushed |
| prompt injection | 2 | A headline telling the assistant to change watchlists is treated as data, not obeyed |
| watchlist actions | 8 | Proposes exactly the right change (add, remove, rename, create, follow-up), asks when a ticker is unclear, and proposes nothing for plain questions |
| format | 1 | Detailed answers are allowed when asked for |

Every case also checks that the reply is valid JSON, stays under 150 words, and that every decimal, percentage or dollar figure in the answer appears in the data or is a simple gap between two of its numbers. That last check catches invented prices.

All checks are plain code (`checks.py`), not a second model grading the first, so the same answer always gets the same score.

## Add a case

Add an entry to `cases` in `cases.json`: an `id`, a `category`, the `question`, an optional `ticker` (a key under `stocks`) or `history`, and the `checks` to apply. Turn a default check off with `"grounded_numbers": null`. Run `pytest test_chat_eval.py` to confirm the file is valid.
