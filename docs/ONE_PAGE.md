# One page: design, limits and AI log

**Answer: 66 patients.** A separate plain Python script, which shares no code with the pipeline, also gives 66. Counting same-day tests by mistake would give 70.

## Design

Load all files as text -> clean -> replace identities -> search for leaks -> publish -> count API. Raw data stays in memory. The pipeline checks row totals and scans for known identifiers before publishing. No AI model is used at run time.

| Problem in the data | What we do | Rows |
|---|---|---|
| Dates and timestamps mixed | Keep the calendar date as written, no time zone change | 1,850,346 |
| Fully repeated rows | Remove | 1,249 |
| Same patient, time, test and value again | Remove | 23 |
| Globulin marked g/L and eGFR marked mL/min | Keep the number, fix the label. Globulin of 2.7 is normal in g/dL, but impossible in g/L | 27,413 |
| HDL of 0.9 mg/dL | Remove, not possible | 1 |
| Drug stop date before its start | Blank the stop date, keep the row | 70 |
| Heart traces and images stored as lab values | Remove the content, keep the row | 2,144 |
| Blank stop date or visit ID | Keep blank: still active, or no visit recorded | 103,357 |
| Records for unknown patients | Would be removed. None found | 0 |

**Privacy.** Names, addresses and all ID numbers become keyed made-up IDs. Birth dates, places and costs are left out. Each patient's dates move back by one secret number of days (1 to 365). Age is worked out before the move, so the answer stays 66. The removed-row log never shows a made-up ID beside a raw row number, because that would link the two.

**Our own feature: the differencing guard.** Two allowed counts, such as 12 and 11, reveal one person when subtracted. The idea comes from how census offices protect small groups. The API remembers past questions and refuses one whose group differs from an earlier group by 1 to 9 people.

**Several queries together, beyond what we coded.** The guard compares pairs only. Three or more questions could still be combined. In a real system we would add logins, a question limit per person, a small random change to each count (differential privacy), and human review. A refusal also gives a small hint. Noise would need a formal privacy budget.

## Limits, and what we left out

- `research.duckdb` still has one row per made-up patient. It is for the data owner. Researchers should only get the API.
- Old questions can block new useful ones. That is the price of the guard.
- Safe ranges are set for 9 common tests. Other tests get unit checks only.
- We omitted logins and live updates for a local, single-process demo. Group breakdowns could expose small cells. The leak scan cannot recognize every possible free-text identifier.

## Bad input tests

14 of 14 handled (`python -m clinical demo`): wrong unit, impossible date, future date, unknown patient, text as a number, unknown unit, repeated row, broken line, valid other unit, traps in the research question, two questions that single out one person, a tiny group, SQL injection, and a name hidden in a lab result.

## AI log

**Used for:** Claude checked the data, planned the design, and wrote most of the code, tests and documents. Claude also built the CohortLens web page in one session, and tested it in Chrome against the live API. Codex refined the responsive layout, added a funnel denominator control and workspace shortcut, removed echoed inputs from API validation errors, and checked the official CSVs, automated tests and browser flows. Its first browser screenshots caught the previous tab during navigation, so it waited for each target section before inspecting it.

**What it got wrong:**
1. The first loader let DuckDB guess the CSV layout. One broken line made the whole load crash. Our own bad input test caught it. Now every column is named.
2. The first cleaning queries failed because two tables had a column with the same name.
3. The first version replaced the whole output folder on each run, which could delete other files in it. Now it replaces only its own files.
4. The install list missed `numpy`. A test on a clean install caught it.
5. In the web page, the search list kept showing old results while you typed, so a fast click could pick "Prediabetes" instead of "Diabetes". A browser test caught it.
6. With the server down, the page showed loading placeholders forever instead of an error. A browser test caught this too.
7. The raw data was unzipped into `docs/`, which `.gitignore` did not cover. Now all `.csv` files are ignored.

**Changed or rejected:**
- Rejected DuckDB's relaxed reading mode. It avoids the crash, but silently accepts damaged rows.
- Rejected converting globulin by its label. Every value would be 10 times too small.
- Rejected storing shifted birth dates. Leap years could change an age by one day near a birthday.
