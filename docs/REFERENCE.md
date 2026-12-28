# Mini Clinical Data Platform: reference document

Dumroo Hackathon 2026, Problem 3. This file says what is being built, so a UI tool (ChatGPT, Lovable) can design screens for it.

## 1. What it does

Four raw patient CSV files go in. One clean, private dataset comes out. Researchers can count patients, but can never see a single person.

It answers this question:

> How many patients aged 18 or over when they started metformin, with type 2 diabetes, had at least one HbA1c above 5.7% after their first metformin date?

**Answer on the official data: 66 patients.**
(If tests on the same day as the first metformin were wrongly counted, it would be 70.)

## 2. Flow

```
4 CSV files -> Load -> Clean -> Make private -> Leak check -> research.duckdb -> Count API -> UI
                 |        |
                 +--------+--> removed_rows.csv + quality_report.json (every removed row, with a reason)
```

1. **Load**: read all four files as plain text, so nothing is changed silently.
2. **Clean**: one date format, generic drug names, one unit per lab test, no repeated rows, no unknown patients.
3. **Make private**: names, addresses and all ID numbers become made-up IDs. Each patient's dates move by one secret number of days.
4. **Leak check**: search the outputs for real names and IDs. If one is found, the run fails and the output is deleted.
5. **Count API**: gives counts only. Refuses counts under 10.

## 3. What makes it different

- **Differencing guard**: two safe-looking counts, such as 66 and 65, reveal one person when subtracted. The API remembers past questions and refuses a new one if it differs from an old one by only 1 to 9 patients.
- **Wrong unit labels caught**: 12,773 globulin rows say `g/L` but hold `g/dL` numbers. Converting them blindly would make every value 10 times too small.
- **Same answer after date shifting**: age is worked out before dates are moved.

## 4. Screens for the UI

1. **Home / Answer**: the research question, the big number, and the steps that lead to it.
2. **Ask a question**: form with diagnosis, drug, lab test, age and sex. Shows a count, or a clear "Refused" card with the reason.
3. **Data quality**: rows read, kept and removed per file, plus a table of rules and how many rows each one touched.
4. **Break it**: list of bad inputs, what we tried, what the system did, pass or fail.
5. **Privacy**: short text on made-up IDs, date shifting, minimum of 10, and the differencing guard.

Style: calm, clinical, trustworthy. White background, dark text, one accent colour. "Refused" is a normal, polite state, not a red error. Must work on a phone.

## 5. API contract

Same address as the page, so use relative URLs such as `/api/summary`. No login. All JSON.

**GET /api/health** -> `{"status":"ok","dataset_ready":true}`

**GET /api/summary**
```json
{"patients": 3539,
 "tables": [{"table":"patients","read":3539,"kept":3539,"removed":0}]}
```

**GET /api/quality**
```json
{"rules": [{"table":"observations","rule":"EXACT_DUPLICATE","action":"removed","rows":1249,"why":"Every column is the same as an earlier row"}]}
```
`action` is `removed`, `changed` or `flagged`.

**GET /api/catalog?kind=diagnosis&q=diab** (`kind` = `diagnosis`, `drug` or `lab`)
```json
{"items": [{"code":"44054006","name":"Diabetes","unit":null}]}
```
For drugs, `code` is the generic name, such as `metformin`.

**GET /api/research-question**
```json
{"question":"How many patients...","status":"ok","count":66,
 "steps":[{"label":"Have type 2 diabetes","status":"ok","count":382}]}
```

**POST /api/count** (every field is optional, but send at least one)
```json
{"diagnoses":["44054006"],
 "drugs":["metformin"],
 "labs":[{"code":"4548-4","op":">","value":5.7,"when":"after_first_drug"}],
 "age":{"min":18,"max":null},
 "sex":null}
```
- `op`: `>`, `>=`, `<`, `<=`, `=`
- `when`: `any`, `before_first_drug`, `after_first_drug` (the first drug in the list; "after" means a later day)
- `age`: age on the day of the first drug in the list, so it needs a drug
- `sex`: `"F"`, `"M"` or `null`

Reply, allowed:
```json
{"status":"ok","count":66,"reason":null,"message":"66 patients match."}
```
Reply, refused:
```json
{"status":"refused","count":null,"reason":"SMALL_COUNT","message":"Fewer than 10 patients match, so no number is shown."}
```
`reason` is `SMALL_COUNT`, `TOO_CLOSE_TO_EARLIER_QUERY`, `COMBINATION_RISK` or `QUESTION_BUDGET_SPENT`.
A badly formed question returns HTTP 422.

**POST /api/compare**: `{"question": {...}, "by": "sex"}` or `"by": "age_band"`. Every part or none:
```json
{"status":"ok","count":66,"reason":null,"message":"66 patients compared.",
 "parts":[{"label":"Female","count":27},{"label":"Male","count":39}]}
```

**GET /api/meta**: version, dataset name and the privacy policy in force. **GET /api/provenance**: run ID, file fingerprints and the evidence for unit changes.

Too many requests return HTTP 429 with a `Retry-After` header. A question over 16 KB returns HTTP 413.

**GET /api/bad-inputs**
```json
{"cases":[{"name":"Impossible date","tried":"...","response":"...","passed":true,"why":"..."}]}
```

## 6. Prompt to paste into ChatGPT or Lovable

> Build the UI described in this document as ONE file called `index.html`, with plain HTML, CSS and JavaScript inside it. No build step and no frameworks. Use relative URLs such as `/api/summary`. Follow the API contract in section 5 exactly and do not invent fields. Build the five screens in section 4 as tabs. Show loading, empty, refused and error states. Escape all text from the API before showing it. Do not put any made-up numbers in the page: every number must come from the API.

Save the result as `frontend/index.html`. The API serves it at `http://localhost:8000`.

## 7. Tools

Python, DuckDB (the store), FastAPI (the API), pytest (tests). No AI model is used at run time, so the same data always gives the same answer.

## 8. Hosting the public demo

`render.yaml` holds every setting for a free [Render](https://render.com) web service. The server peaked at 185 MB on Linux, and the free plan has 512 MB. `python -m clinical host` starts the same server locally.

No dataset is uploaded. On its first start the server invents 900 patients with the same kinds of faults as the official files, runs the real pipeline, and refuses to start if the answer is not the known one. The free plan clears its disk on restart. The dataset, the secret key and the question history are lost together, so an old answer never describes the new patients. The demo's numbers change for the same reason.

`python tests/browser_check.py URL` clicks through the whole page in a real browser, on a local or live server. It needs `playwright`.

## 9. Files

| File | Job |
|---|---|
| `clinical/ingest.py`, `normalize.py`, `drugs.py` | Read and clean |
| `clinical/config/rules.json` | Units, possible ranges, brand names. Change rules here |
| `clinical/privacy.py` | Made-up IDs, date shifts, leak check |
| `clinical/provenance.py` | Fingerprints, and the evidence for unit changes |
| `clinical/pipeline.py` | Runs the steps in order |
| `clinical/guard.py` | Decides if a number is safe with all earlier ones |
| `clinical/query.py`, `api.py`, `limits.py` | Counting, web API, request limits |
| `clinical/sample.py`, `hosted.py` | Invented patients, public demo |
| `clinical/badinputs.py` | The bad input tests |
| `frontend/index.html` | The page |

`private/pseudonym.key` makes the made-up IDs. Deleting `private/question_history.jsonl` resets the guard, so only the data owner should do that.
