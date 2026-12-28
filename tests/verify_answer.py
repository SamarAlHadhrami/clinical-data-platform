"""Second opinion on the research question: plain Python on the raw files, sharing no code with the pipeline.

    python tests/verify_answer.py path/to/folder
"""
import csv
import sys
from pathlib import Path

folder = Path(sys.argv[1])


def read(name):
    with (folder / f"{name}.csv").open(newline="", encoding="utf-8") as f:
        yield from csv.DictReader(f)


csv.field_size_limit(10**8)
birth = {r["Id"]: r["BIRTHDATE"] for r in read("patients")}
diabetes = {r["PATIENT"] for r in read("conditions") if r["CODE"] == "44054006"}
first = {}
for r in read("medications"):
    if "metformin" in r["DESCRIPTION"].lower():
        first[r["PATIENT"]] = min(r["START"][:10], first.get(r["PATIENT"], "9999"))
adults = {p for p, day in first.items()
          if p in diabetes and day >= f"{int(birth[p][:4]) + 18}{birth[p][4:]}"}
later, same_day_too = set(), set()
for r in read("observations"):
    p = r["PATIENT"]
    if r["CODE"] == "4548-4" and p in adults and float(r["VALUE"]) > 5.7:
        if r["DATE"][:10] > first[p]:
            later.add(p)
        if r["DATE"][:10] >= first[p]:
            same_day_too.add(p)
print(f"Answer: {len(later)}  (it would be {len(same_day_too)} if same-day tests were wrongly counted)")
