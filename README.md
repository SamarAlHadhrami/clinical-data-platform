<p align="center">
  <img src="https://raw.githubusercontent.com/SamarAlHadhrami/clinical-data-platform/enhanced-demo/docs/images/banner.png" alt="CohortLens. Clinical Data and Privacy Intelligence" width="100%">
</p>

<h3 align="center">
  <a href="https://cohortlens-ke66.onrender.com">Live Website</a>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="https://youtu.be/FIJh9zyiP3s">Demo Video</a>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="https://github.com/SamarAlHadhrami/clinical-data-platform/blob/enhanced-demo/docs/Project-Proposal.pdf">Project Proposal</a>
</h3>

CohortLens turns four raw patient files into one clean, private dataset. Researchers ask questions and get counts, never a patient record. Built for Dumroo Hackathon 2026, Problem 3.

> **How many patients aged 18 or over when they started metformin, with type 2 diabetes, had at least one HbA1c above 5.7% after their first metformin date?**
>
> **66 patients** on the official dataset.

![Research overview on the official dataset](https://raw.githubusercontent.com/SamarAlHadhrami/clinical-data-platform/enhanced-demo/docs/images/overview.png)

## Two versions

| | Submitted | Enhanced |
|---|---|---|
| Where | [`main`, commit `7c11f74`](https://github.com/SamarAlHadhrami/clinical-data-platform/commit/7c11f7487b32b7607a8570ab7590964da5582090) | [`enhanced-demo` branch](https://github.com/SamarAlHadhrami/clinical-data-platform/tree/enhanced-demo) |
| What it is | The hackathon entry. Its code has not changed | Written after the deadline. Runs the live website |
| Official answer | 66 | 66 |
| Video file | [Submitted version](https://github.com/SamarAlHadhrami/clinical-data-platform/blob/enhanced-demo/docs/media/CohortLens-demo.mp4) | [Enhanced version](https://github.com/SamarAlHadhrami/clinical-data-platform/blob/enhanced-demo/docs/media/CohortLens-demo-enhanced.mp4) |

The proposal describes the submitted version. The rest of this page describes the enhanced one.

**The live website uses 900 invented patients, so its numbers differ from the official results here.** The official files are never uploaded. The free server sleeps when unused, so the first visit can take about a minute.

## Key features

**Protected questions.** Groups under 10 are refused. So is any question that, combined with one or two earlier answers, would describe fewer than 10 people.

![A question refused because it is too close to an earlier one](https://raw.githubusercontent.com/SamarAlHadhrami/clinical-data-platform/enhanced-demo/docs/images/refusal.png)

**Unit labels checked against the human body.** In 12,773 blood samples, globulin and total protein carry each other's unit label. CohortLens repairs both and shows the evidence.

![Evidence for each corrected unit label](https://raw.githubusercontent.com/SamarAlHadhrami/clinical-data-platform/enhanced-demo/docs/images/units.png)

**A workspace for researchers.** Filter by diagnosis, medication, lab result, age and sex, then compare groups under the same privacy rules.

![Research workspace with a comparison by sex](https://raw.githubusercontent.com/SamarAlHadhrami/clinical-data-platform/enhanced-demo/docs/images/workspace.png)

**Attacks you can run.** The Resilience lab sends five real attacks to the server and shows its real replies.

**Traceable results.** Every removed row has a logged reason, and every input file has a SHA-256 fingerprint.

## Architecture

```mermaid
flowchart LR
    A[4 raw CSV files] --> B[Clean<br>dates, drugs, units, repeats]
    B --> C[Made-up IDs<br>and date shift]
    C --> D{Leak check}
    D -- name or ID found --> X[Publish nothing]
    D -- clean --> E[(Private dataset)]
    E --> F{Privacy guard}
    H[(Question history)] <--> F
    F -- safe --> G[Count]
    F -- unsafe --> J[Refusal with a reason]
    G ~~~ Z["#nbsp;#nbsp;#nbsp;#nbsp;#nbsp;#nbsp;#nbsp;#nbsp;#nbsp;#nbsp;#nbsp;#nbsp;"]
    style Z fill:none,stroke:none
```

| Layer | Technology |
|---|---|
| Pipeline and storage | Python, DuckDB |
| Privacy guard | NumPy, HMAC-SHA-256 |
| API | FastAPI, Pydantic, Uvicorn |
| Website | One HTML, CSS and JavaScript file, with nothing loaded from other sites |
| Tests and hosting | pytest, Playwright, GitHub Actions, Render |

## Verified results

| Check | Result |
|---|---|
| Official answer, and a separate script that shares no pipeline code | 66 and 66 |
| Official rows read, kept and removed | 1,891,032 = 1,889,759 + 1,273 |
| Generated datasets with a known answer | 8 of 8 match |
| Bad inputs handled | 17 of 17 (submitted version: 14 of 14) |
| Automatic tests, [run on Windows and Linux](https://github.com/SamarAlHadhrami/clinical-data-platform/actions/workflows/tests.yml) | 79 of 79 |

## Setup

You need Python 3.10 or newer.

```
git clone -b enhanced-demo https://github.com/SamarAlHadhrami/clinical-data-platform.git
cd clinical-data-platform
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # Windows
source .venv/bin/activate             # Mac or Linux
python -m pip install -r requirements.txt
```

Download the official data from the hackathon brief and unzip it outside this folder. Then:

```
python -m clinical run --data path/to/coherent-clinical-data-csv
python -m clinical demo
python -m clinical serve
```

Open http://localhost:8000. To try it without the official data, run `python -m clinical sample --data sample --seed 7` first and use `--data sample`. It prints the right answer, so you can check ours.

To run the submitted version, use `git checkout 7c11f74` and follow the [README in that commit](https://github.com/SamarAlHadhrami/clinical-data-platform/blob/7c11f7487b32b7607a8570ab7590964da5582090/README.md).

## Limits

This is not complete anonymity. A small group reached through a long chain of questions could still get past the guard, and there are no logins. The private dataset has one row per made-up patient, so it must stay with the data owner.

More detail: [design, limits and AI log](https://github.com/SamarAlHadhrami/clinical-data-platform/blob/enhanced-demo/docs/ONE_PAGE.md) · [technical reference](https://github.com/SamarAlHadhrami/clinical-data-platform/blob/enhanced-demo/docs/REFERENCE.md) · [demo guide](https://github.com/SamarAlHadhrami/clinical-data-platform/blob/enhanced-demo/DEMO.md)

---

Data: [Coherent Data Set](https://registry.opendata.aws/synthea-coherent-data/), MITRE, CC BY 4.0. All patients are synthetic. Screenshots show the official dataset. For research demonstration, not clinical use.
