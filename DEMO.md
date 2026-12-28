# CohortLens: two-minute demo

Videos: [enhanced version](docs/media/CohortLens-demo-enhanced.mp4) and [submitted version](docs/media/CohortLens-demo.mp4). To show the enhanced version live, on the official data:

```
python -m clinical run --data path/to/coherent-clinical-data-csv --label "Coherent Data Set, MITRE"
python -m clinical demo
python -m clinical serve
```

Open http://localhost:8000. For a clean start, stop the server and delete `private/question_history.jsonl`. Keep `private/pseudonym.key`.

| Time | Show | Say |
|---|---|---|
| 0:00 | **Research overview** | "Four raw files, 1.9 million rows, one question. The answer is 66, and separate code agrees." |
| 0:20 | Funnel and pipeline | "Each step adds one requirement. If the leak check finds one real name, nothing is published." |
| 0:35 | **Edit in workspace**, Count patients, compare By sex | "Researchers get counts, never records. A comparison shows every part or none." |
| 0:55 | Change 5.7 to 5.8, Count patients | "Subtracting this from the last answer would describe a few people, so it is refused." |
| 1:10 | **Data quality**, unit labels | "Globulin and protein carry each other's unit in 12,773 samples. We repair both and show why." |
| 1:25 | **Resilience lab**, Run all attacks | "Five real attacks. In the third, no two groups are close, but three answers together would expose 3 people." |
| 1:45 | **Privacy center**, limitations | "This is not complete anonymity, and we say what is missing." |

**Likely questions**

- *Why 66 and not 70?* Four patients only have a qualifying test on the day they started metformin. The brief says a later day.
- *Where do I add a unit or a brand?* `clinical/config/rules.json`.
- *Where is the limit of 10?* `MIN_COUNT` in `clinical/guard.py`.
- *Why not add noise?* The brief asks for a count that must match. Noise needs a formal privacy budget, so it is listed as future work.
