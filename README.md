<p align="center">
  <img src="https://raw.githubusercontent.com/SamarAlHadhrami/clinical-data-platform/0784094bd09506a5697122726e297257f3f51fd8/docs/images/banner.png" alt="CohortLens. Clean data, useful answers, protected patients" width="100%">
</p>

<h3 align="center">
  <a href="https://cohortlens-ke66.onrender.com">Live Website</a>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="https://youtu.be/e1LeYFXYXFg">Demo Video</a>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="https://github.com/SamarAlHadhrami/clinical-data-platform/blob/0784094bd09506a5697122726e297257f3f51fd8/docs/Project-Proposal.pdf">Project Proposal</a>
</h3>

<p align="center"><sub>The website and video show a newer version than the code here. The website uses invented patients, so its numbers differ.</sub></p>

CohortLens turns four raw patient files into one clean, private dataset. Researchers ask questions and get counts, never a patient record. Built for Dumroo Hackathon 2026, Problem 3.

> **How many patients aged 18 or over when they started metformin, with type 2 diabetes, had at least one HbA1c above 5.7% after their first metformin date?**
>
> **66 patients** on the official dataset.

![Research overview on the official dataset](https://raw.githubusercontent.com/SamarAlHadhrami/clinical-data-platform/0784094bd09506a5697122726e297257f3f51fd8/docs/images/submitted/overview.png)

## Key features

**Protected questions.** Groups under 10 are refused. So is any question whose group differs from an earlier one by 1 to 9 people, because subtracting the two answers could reveal a person.

![A question refused because it is too close to an earlier one](https://raw.githubusercontent.com/SamarAlHadhrami/clinical-data-platform/0784094bd09506a5697122726e297257f3f51fd8/docs/images/submitted/refusal.png)

**Wrong unit labels corrected.** 27,413 lab results had a label that did not fit their number. CohortLens keeps the number, fixes the label and records the change.

![Corrected laboratory unit labels](https://raw.githubusercontent.com/SamarAlHadhrami/clinical-data-platform/0784094bd09506a5697122726e297257f3f51fd8/docs/images/submitted/units.png)

**Attacks you can run.** The Resilience lab sends four real attacks to the server and shows its real replies.

![Four attacks, all blocked](https://raw.githubusercontent.com/SamarAlHadhrami/clinical-data-platform/0784094bd09506a5697122726e297257f3f51fd8/docs/images/submitted/resilience.png)

**Same answer after date shifting.** Each patient's dates move back by one secret number of days. Age is worked out first, so the answer stays 66.

**Every row accounted for.** Each removed row is logged with a reason.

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
| Made-up IDs | HMAC-SHA-256 with a secret key |
| API | FastAPI, Pydantic, Uvicorn |
| Website | One HTML, CSS and JavaScript file, with nothing loaded from other sites |
| Tests | pytest |

## Verified results

| Check | Result |
|---|---|
| Official answer, and a separate script that shares no pipeline code | 66 and 66 |
| Official rows read, kept and removed | 1,891,032 = 1,889,759 + 1,273 |
| Bad inputs handled | 14 of 14 |
| Automatic tests | 18 of 18 |

Counting tests taken on the first metformin day by mistake would give 70.

## Setup

You need Python 3.10 or newer.

```
git clone https://github.com/SamarAlHadhrami/clinical-data-platform.git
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

Open http://localhost:8000. The run takes about 15 seconds and works on any folder with the same layout. To check the code, run `python -m pytest` and `python tests/verify_answer.py path/to/coherent-clinical-data-csv`.

## Limits

This is not complete anonymity. The guard compares pairs of questions, so three or more could still be combined, and there are no logins. The private dataset has one row per made-up patient, so `out/` and `private/` must stay with the data owner.

More detail: [design, limits and AI log](docs/ONE_PAGE.md) · [technical reference](docs/REFERENCE.md) · [demo guide](DEMO.md)

---

Data: [Coherent Data Set](https://registry.opendata.aws/synthea-coherent-data/), MITRE, CC BY 4.0. All patients are synthetic. Screenshots show the official dataset. For research demonstration, not clinical use.
