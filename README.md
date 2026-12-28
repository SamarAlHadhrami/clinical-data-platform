<h1 align="center">CohortLens</h1>
<p align="center"><b>Clinical Data &amp; Privacy Intelligence</b><br>Raw patient files in. Safe, traceable answers out. Never a patient.</p>

<p align="center">
  <!-- LIVE DEMO: after deploying, replace this line with <b><a href="https://YOUR-NAME.onrender.com">Live demo</a></b><br> -->
  <b>Live demo: being set up</b> (<a href="#put-it-online">deploy your own copy</a>)<br>
  <a href="docs/media/CohortLens-demo.mp4">Demo video</a> (2 minutes, shows the submitted version) ·
  <a href="docs/ONE_PAGE.md">Design, limits and AI log</a> ·
  <a href="https://github.com/SamarAlHadhrami/clinical-data-platform/commit/7c11f7487b32b7607a8570ab7590964da5582090">Original submission</a>
</p>

[![tests](https://github.com/SamarAlHadhrami/clinical-data-platform/actions/workflows/tests.yml/badge.svg?branch=enhanced-demo)](https://github.com/SamarAlHadhrami/clinical-data-platform/actions/workflows/tests.yml)

> **Which version is this?** This is the `enhanced-demo` branch, version 2. It was written after the hackathon deadline. The version submitted to Dumroo Hackathon 2026, Problem 3, is commit [`7c11f74`](https://github.com/SamarAlHadhrami/clinical-data-platform/commit/7c11f7487b32b7607a8570ab7590964da5582090) on `main` and has not changed.

![Research overview on the official dataset](docs/images/overview.png)

## The answer

> How many patients aged 18 or over when they started metformin, with type 2 diabetes, had at least one HbA1c above 5.7% after their first metformin date?

**66 patients**, on the official data. Counting same-day tests by mistake would give 70.

| How we know | Result |
|---|---|
| Separate script that shares no code with the pipeline | 66 |
| Generated datasets where the right answer is known in advance | 8 of 8 match, including every removed row |
| Same data with another secret key, so other IDs and other date shifts | Same answer, same gaps, same ages |
| Bad inputs planted on purpose | 17 of 17 handled |
| Automatic tests | 79 of 79 pass, on Windows and Linux |

On the official files the pipeline read 1,891,032 rows, kept 1,889,759 and logged a reason for each of the 1,273 it removed.

## What makes it different

**It adds up your questions.** Two safe counts can be subtracted to describe one person, and so can three. On the official data, "patients with diabetes", then "women with diabetes", then "men with diabetes who have a blood pressure reading" isolates 3 people, although no two of those groups are close. CohortLens refuses the third question.

![A refused question](docs/images/refusal.png)

**It proves its unit fixes.** In 12,773 blood samples, globulin and total protein carry each other's unit label. Trusting the labels would publish values that are not possible in a human. CohortLens repairs both and shows the evidence.

![Unit labels that were not trusted](docs/images/units.png)

**It can be traced.** Every input file and the rule set have a SHA-256 fingerprint. The same files and rules always give the same run ID.

![Research workspace with a comparison](docs/images/workspace.png)

**You can attack it.** The Resilience lab sends five real attacks to the server and shows the real replies.

![Resilience lab](docs/images/resilience.png)

## How it works

```mermaid
flowchart LR
    A[4 raw CSV files] --> B[Load as text<br>in memory]
    B --> C[Clean<br>dates, drugs, units, repeats]
    C --> D[Made-up IDs<br>and date shift]
    D --> E{Leak check}
    E -- a real name or ID found --> X[Stop. Publish nothing]
    E -- clean --> F[(research.duckdb)]
    C --> R[removed_rows.csv<br>quality_report.json]
    F --> G{Disclosure guard}
    H[(Question history)] <--> G
    G -- safe --> I[Count]
    G -- unsafe --> J[Refusal with a reason]
    K[CohortLens page] --> L[Rate limits] --> G
```

| Before a number is shown | |
|---|---|
| Group size | At least 10 patients |
| Two answers | Never differ by 1 to 9 patients |
| Three answers | No sum or difference describes 1 to 9 patients |
| All answers together | No weighted mix isolates a small cell, or two of them |
| Comparisons | Every part is safe, or no part is shown |
| Memory | Written to disk before the number is returned, so a restart does not clear it |

## Quick start

Python 3.10 or newer.

```
python -m venv .venv
.\.venv\Scripts\Activate.ps1          (Windows)
source .venv/bin/activate             (Mac or Linux)
python -m pip install -r requirements.txt
```

**With the official data.** Download it from the problem statement and unzip it. It is not in this repository.

```
python -m clinical run --data path/to/coherent-clinical-data-csv
python -m clinical demo
python -m clinical serve
```

**Without it.** This makes invented patients and prints the right answer first, so you can check ours.

```
python -m clinical sample --data sample --seed 7
python -m clinical run --data sample
```

Then open http://localhost:8000. The run takes about 15 seconds on the official data.

| Command | What it does |
|---|---|
| `python -m clinical ask` | Shows the research question again |
| `python -m clinical host` | Starts the public demo with invented patients |
| `python -m pytest` | Runs the automatic tests |
| `python tests/verify_answer.py path/to/folder` | Checks 66 with separate code |
| `python tests/browser_check.py http://localhost:8000` | Clicks through the whole page in a real browser (needs `playwright`) |

## Put it online

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/SamarAlHadhrami/clinical-data-platform/tree/enhanced-demo)

`render.yaml` holds every setting, and the free plan is enough: the server peaked at 185 MB on Linux, and the plan has 512 MB. **No dataset is uploaded.** On its first start the server invents 900 patients with the same kinds of faults as the official files, runs the real pipeline, and refuses to start if the answer is not the known one.

The free plan clears its disk on restart. The dataset, the secret key and the question history live and are lost together, so an old answer never describes the new patients. That is why the demo's numbers change, and are never 66 by design.

A free server sleeps when unused, so the first visit can take about a minute.

## Privacy: what this does not do

- **This is not complete anonymity.** `research.duckdb` has one row per made-up patient. Keep it, `out/` and `private/` with the data owner. Researchers should only use the API.
- A small group spread over three or more cells, reached with four or more answers, could get past the guard. Differential privacy would close this.
- There are no logins. Sessions and rate limits slow people down but do not say who they are.
- A refusal is a small hint. Old questions can block useful new ones.
- Run one server per dataset. Publishing two versions of the same dataset is not covered.
- The leak check finds known names and IDs. It may miss new free text.

`private/pseudonym.key` makes the made-up IDs. Deleting `private/question_history.jsonl` resets the guard, so only the data owner should do that.

## Where things are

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
| `clinical/badinputs.py` | The 17 bad input tests |
| `frontend/index.html` | The page. One file, nothing loaded from other sites |

![Phone layout](docs/images/phone.png)

Data: [Coherent Data Set](https://registry.opendata.aws/synthea-coherent-data/), MITRE, CC BY 4.0. All patients are synthetic. Screenshots show the official data, except the phone layout, which shows invented patients.
