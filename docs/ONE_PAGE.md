# One page: design, limits and AI log

*Version 2, written after the deadline. The submitted page is in [commit 7c11f74](https://github.com/SamarAlHadhrami/clinical-data-platform/blob/7c11f7487b32b7607a8570ab7590964da5582090/docs/ONE_PAGE.md).*

**Answer: 66 patients.** A separate plain Python script, which shares no code with the pipeline, also gives 66. Counting same-day tests by mistake would give 70.

## Design

Load all files as text -> clean -> replace identities -> search for leaks -> publish -> count API. Raw data stays in memory. The pipeline checks row totals and scans for known identifiers before publishing. No AI model is used at run time.

| Problem in the data | What we do | Rows |
|---|---|---|
| Dates and timestamps mixed | Keep the calendar date as written, no time zone change | 1,850,346 |
| Fully repeated rows | Remove | 1,249 |
| Same patient, time, test and value again | Remove | 23 |
| Globulin marked g/L and eGFR marked mL/min | Keep the number, fix the label. Globulin of 2.7 is normal in g/dL, but impossible in g/L. The eGFR test code is defined per 1.73 m2, so its label was incomplete | 27,413 |
| Total protein marked g/dL, but with g/L numbers (60 to 80) | Convert to g/dL. In all 12,773 samples the globulin from the same patient and time carries the opposite label, so the two were swapped at the source | 12,773 |
| Creatinine above 20 mg/dL | Keep and flag. Unusual, but we cannot prove it wrong | 179 |
| HDL of 0.9 mg/dL | Remove, not possible | 1 |
| Drug stop date before its start | Blank the stop date, keep the row | 70 |
| Heart traces and images stored as lab values | Remove the content, keep the row | 2,144 |
| Blank stop date or visit ID | Keep blank: still active, or no visit recorded | 103,357 |
| Records for unknown patients | Would be removed. None found | 0 |

**Privacy.** Names, addresses and all ID numbers become keyed made-up IDs. Birth dates, places and costs are left out. Each patient's dates move back by one secret number of days (1 to 365). Age is worked out before the move, so the answer stays 66. The removed-row log never shows a made-up ID beside a raw row number, because that would link the two.

**Our own feature: the differencing guard.** Two allowed counts, such as 12 and 11, reveal one person when subtracted. The idea comes from how census offices protect small groups. The API remembers past questions and refuses one whose group differs from an earlier group by 1 to 9 people.

**Several queries together.** The guard also checks every sum and difference of three answers, and uses a linear query audit to test whether any mix of all answers isolates a small cell, or two. Each dataset has a budget of 300 different questions. Comparisons show all parts or none. What remains: a small group spread over three or more cells, reached with four or more answers. In a real system we would add logins, a small random change to each count (differential privacy), and human review. A refusal also gives a small hint. Noise would need a formal privacy budget.

## Limits, and what we left out

- `research.duckdb` still has one row per made-up patient. It is for the data owner. Researchers should only get the API.
- Old questions can block new useful ones. That is the price of the guard.
- Possible ranges are set for 21 common tests. Other tests get unit checks only.
- There are no logins. Sessions and rate limits slow people down but do not identify them. One server process owns one dataset. The leak scan cannot recognize every possible free-text identifier.

## Bad input tests

17 of 17 handled (`python -m clinical demo`): wrong unit, impossible date, future date, unknown patient, text as a number, unknown unit, repeated row, broken line, valid other unit, traps in the research question, swapped unit labels, two questions that single out one person, three questions that single out four, a restart to clear the memory, a tiny group, SQL injection, and a name hidden in a lab result.

## AI log

**Used for:** Claude checked the data, planned the design, and wrote most of the code, tests and documents. Claude also built the CohortLens web page in one session, and tested it in Chrome against the live API. Codex refined the responsive layout, added a funnel denominator control and workspace shortcut, removed echoed inputs from API validation errors, and checked the official CSVs, automated tests and browser flows. Its first browser screenshots caught the previous tab during navigation, so it waited for each target section before inspecting it.

**What it got wrong:**
1. The first loader let DuckDB guess the CSV layout. One broken line made the whole load crash. Our own bad input test caught it. Now every column is named.
2. The first cleaning queries failed because two tables had a column with the same name.
3. The first version replaced the whole output folder on each run, which could delete other files in it. Now it replaces only its own files.
4. The install list missed `numpy`. A test on a clean install caught it.
5. In the web page, the search list kept showing old results while you typed, so a fast click could pick "Prediabetes" instead of "Diabetes". A browser test caught it.
6. With the server down, the page showed loading placeholders forever instead of an error. A browser test caught this too.
7. The submitted version missed half of a fault. It fixed the globulin label, but published 12,773 total protein values ten times too high. Checking the middle value of every test found it. The answer of 66 does not use protein.
8. The submitted guard could be beaten with three questions, which isolated 3 people in the official data.
9. The first fix for that was not enough either. An attack test that tries every sum of three answers found a group it missed. Now those sums are checked directly.
10. A blank Unix line inside a Windows file stopped the load on Linux only. The first automatic run on GitHub caught it.
11. The raw data was unzipped into `docs/`, which `.gitignore` did not cover. Now all `.csv` files are ignored.

**Changed or rejected:**
- Rejected DuckDB's relaxed reading mode. It avoids the crash, but silently accepts damaged rows.
- Rejected converting globulin by its label. Every value would be 10 times too small.
- Rejected storing shifted birth dates. Leap years could change an age by one day near a birthday.
