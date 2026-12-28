# CohortLens: two-minute demo

**Before you start** (not in the video)

```
python -m clinical run --data path/to/coherent-clinical-data-csv
python -m clinical demo
python -m clinical serve
```

Open `http://localhost:8000`. For a clean start, stop the server, delete `private/question_history.jsonl`, and start it again. Keep `private/pseudonym.key`.

| Time | Show | Say |
|---|---|---|
| 0:00 | **Research overview**: question and answer | "Four raw files, about 1.9 million rows, one question. The answer is 66 patients, and separate code that shares nothing with the pipeline agrees." |
| 0:15 | Scroll to the funnel, then the pipeline | "Each step adds one condition. Raw data stays in memory. If the leak check finds one real name, nothing is published." |
| 0:30 | **Data quality**: corrected unit labels | "Globulin is labelled grams per litre, but 2.7 only makes sense per decilitre. Trusting the label would make every value ten times too small. We kept the number and fixed the label." |
| 0:45 | Search the rule table for `duplicate` | "Every rule reports how many rows it touched and why. Every removed row is logged." |
| 0:55 | **Research workspace**: Research question, then Count patients | "Researchers build a question and get a count, never a record." |
| 1:10 | Change 5.7 to 5.8, Count patients | "This is our own feature. The new group is safe in size, but subtracting it from the last answer would describe the few people in between. So it is refused." |
| 1:25 | **Resilience lab**: Run all attacks | "Four live attacks: a tiny group, subtraction, SQL injection and a patient ID lookup. These are real replies from the server." |
| 1:40 | Scroll to the bad-input tests | "14 deliberate faults, from 30 February to a patient name hidden in a lab result. All handled." |
| 1:50 | **Privacy center**: Known limitations | "The guard compares pairs of questions. Three or more could still be combined, so a real deployment needs query limits and differential privacy." |

**If something goes wrong:** `python -m clinical ask` prints the answer and `python -m clinical demo` prints the 14 tests, both without the browser.

**Likely questions in the final round**

- *Why 66 and not 70?* Four patients only have a qualifying test on the same day as their first metformin. The brief says a later day.
- *Where would you add a unit or a drug brand?* `clinical/config/rules.json`.
- *Where is the count limit?* `MIN_COUNT` in `clinical/query.py`.
