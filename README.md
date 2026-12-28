# CohortLens

**Clinical Data & Privacy Intelligence.** Our Mini Clinical Data Platform for Dumroo Hackathon 2026, Problem 3. It turns four raw patient CSV files into one clean, private dataset, and answers count questions without showing any patient.

**Answer to the research question on the official data: 66 patients.**

The question asks how many patients had a diabetes diagnosis (SNOMED 44054006) on any date, were at least 18 at their earliest metformin start, and later had HbA1c (LOINC 4548-4) strictly above 5.7%. We use the calendar day as written. Including same-day tests would raise the result to 70.

On the official files the pipeline read 1,891,032 rows, kept 1,889,759 and logged 1,273 removals. The cohort narrowed from 3,539 patients to 382 with diabetes, 215 with metformin, 215 eligible adults and 66 qualifying patients. All displayed counts come from the local API.

[Design, limitations and AI log](docs/ONE_PAGE.md) | [Demo guide](DEMO.md) | [Submission checklist](SUBMISSION_CHECKLIST.md)

## Set up

You need Python 3.10 or newer.

```
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# On macOS or Linux use this activation command instead
# source .venv/bin/activate
python -m pip install -r requirements.txt
```

Download the synthetic dataset linked on page 1 of the official Dumroo Problem 3 brief and unzip it outside the repository. Point --data to the folder containing patients.csv, conditions.csv, medications.csv and observations.csv. Never use real patient data. Run commands from the repository root. On Windows you can substitute .venv/Scripts/python.exe for python if activation is disabled.

## Run the pipeline (one command, any folder with the same layout)

```
python -m clinical run --data path/to/coherent-clinical-data-csv
```

It takes about 15 seconds and prints the rows removed, the rules used and the answer. Results go to `out/`:

| File | What it holds |
|---|---|
| `research.duckdb` | The clean, private dataset |
| `removed_rows.csv` | Every removed row: file, row number, reason. Data rows are counted from 1, without the header. For `MALFORMED_LINE` it is the line number |
| `quality_report.json` | Rows read, kept and removed, and how many rows each rule touched |

## Open CohortLens

```
python -m clinical demo           (once, records the bad input tests)
python -m clinical serve
```

Open [CohortLens](http://localhost:8000/). Choose **Edit in workspace** to reproduce the question, then select **Count patients**. Change the threshold to 5.8 to demonstrate differencing protection on the official data. The page is one file, `frontend/index.html`, with no build step and nothing loaded from the internet. Every result comes from the API.

| Section | What it shows |
|---|---|
| Research overview | The question, the answer, how the cohort narrows, and the pipeline |
| Research workspace | Build a question from diagnoses, drugs, labs, age, sex and timing, then count |
| Data quality | Rows read, kept and removed, and every cleaning rule with its reason |
| Resilience lab | The recorded bad input tests, and four attacks you can run live |
| Privacy center | How patients are protected, and what is not solved yet |

See `DEMO.md` for a two-minute tour.

## Other commands

```
python -m clinical ask            show the research question again
python -m clinical demo           run all 14 bad input tests
python -m clinical serve          start the API at http://localhost:8000
python -m pytest                  run the automatic tests
python tests/verify_answer.py path/to/folder     check 66 with separate code
```

Ask your own question by sending JSON to `POST /api/count`. The page `http://localhost:8000/docs` lets you try it.

## Privacy boundaries

Run one local server process per dataset. Stop it before rebuilding. For a separate dataset, supply matching `--out` and `--private` paths to the pipeline and server, and the same `--out` to the demo. Protect those directories even if you choose custom paths. The API has no authentication or rate limits. The differencing check compares pairs within one shared history. It cannot guarantee safety across multiple releases or arbitrary combinations of questions. The leak scan checks known identifiers and name patterns and may miss novel free text.

## The secret key

The first run makes `private/pseudonym.key`. The same key always gives the same made-up IDs. You can set `CLINICAL_KEY` instead. The `private/` and `out/` folders are in `.gitignore`. Never upload them.

`private/question_history.jsonl` is the API's memory of past questions. Deleting it resets the differencing guard, so only the data owner should do that.

## Where things are

| File | Job |
|---|---|
| `clinical/ingest.py` | Read the CSV files, log broken lines |
| `clinical/normalize.py` | Cleaning rules |
| `clinical/config/rules.json` | Units, safe ranges, brand names. Change rules here |
| `clinical/drugs.py` | Generic drug names |
| `clinical/privacy.py` | Made-up IDs, date shifts, leak check |
| `clinical/pipeline.py` | Runs the steps in order |
| `clinical/query.py` | Safe counting and the differencing guard |
| `clinical/api.py` | Web API |
| `clinical/badinputs.py` | The 14 bad input tests |
| `frontend/index.html` | The CohortLens web page |

Data: Coherent Data Set, MITRE, CC BY 4.0. All patients are synthetic.
