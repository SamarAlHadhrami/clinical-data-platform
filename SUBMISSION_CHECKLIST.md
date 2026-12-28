# Submission checklist

*This records the submitted version, commit 7c11f74. For version 2, see the README.*

Based on the official Problem 3 brief. Deadline: 28 Dec 2026, 7:00 PM IST.

## Judging criteria

| Points | Criterion | Evidence |
|---|---|---|
| 25 | Data correctness | Answer of 66, matched by `tests/verify_answer.py`. Read = kept + removed is enforced on every run |
| 25 | Privacy and safety, with bad input tests | Leak check, minimum of 10, differencing guard, 14 tests, Resilience lab |
| 20 | Code quality | Small modules, one rules file, automatic tests in `tests/test_platform.py` |
| 15 | Original thinking | Differencing guard, and correcting wrong unit labels instead of converting them |
| 15 | Demo and explanation, with AI log | `DEMO.md`, `docs/ONE_PAGE.md`, CohortLens UI |

## Required by the brief

- [x] All four files load into one store, and every removed row is logged with a reason
- [x] One date format, generic drug names, one unit per lab test, rows counted per rule
- [x] Names, addresses and all ID numbers replaced with stable made-up IDs
- [x] Count API by diagnosis, lab value and drug, refusing counts under 10
- [x] Written answer on combined queries (`docs/ONE_PAGE.md`)
- [x] At least three bad inputs, with responses shown
- [x] Data folder is an option, with no patient IDs or answers in the pipeline code
- [x] One page with design, limits, what was left out, and AI log
- [x] Bonus: date shifting, with the answer unchanged
- [x] Bonus: a feature of our own, with where the idea came from

## Final checks

- [x] Process the official synthetic CSVs and verify the answer independently (66).
- [x] Run the automated suite (18 passed) and bad-input suite (14 passed).
- [x] Exercise all seven API routes and test the five sections on desktop and mobile Chromium layouts.
- [x] Check that all four live demonstrations block the attempted disclosure.
- [x] Review the release file list for data, credentials, private outputs and recording files.
- [ ] Confirm judges can access the [repository](https://github.com/SamarAlHadhrami/clinical-data-platform).
- [ ] Attach the separately recorded demo showing the answer and bad inputs. Verify playback and sharing permissions.
- [ ] Review the AI log for team accuracy and submit the repository, one-page explanation and demo before the deadline. Save the receipt.
