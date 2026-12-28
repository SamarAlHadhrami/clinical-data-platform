"""Try to break the pipeline on purpose.

Builds a small made-up data folder where the right answer is 12. Almost every bad row is a trap:
if the pipeline accepted it, the answer would go up.
"""
import csv
import json
import tempfile
from datetime import date
from pathlib import Path

import duckdb

from .ingest import COLUMNS
from .pipeline import DATABASE, run
from .privacy import LeakFound
from .query import RESEARCH_STEPS, Lab, Question, SafeCounter

RESULTS = "bad_input_results.json"
EXPECTED = 12
TODAY = date(2026, 1, 1)
METFORMIN = "24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet"
# What would go wrong without the check. Shown next to each result.
WHY = {
    "Lab result in the wrong unit": "Kept as 48%, it would count as far above 5.7% and add a patient to the answer.",
    "Impossible date": "Many tools turn 30 February into 1 or 2 March, which invents a date nobody recorded.",
    "Future date": "It would count as 'after metformin' for ever.",
    "Unknown patient": "We know no age and no diagnosis for this person, so the record supports no answer.",
    "Text instead of a number": "Reading 'high' as zero or as a number would be a guess.",
    "Unknown unit": "A number without a known unit has no meaning.",
    "Repeated row": "A repeat is not new evidence and would inflate row counts.",
    "Broken CSV line": "Shifted columns can put one patient's value in another field.",
    "Another valid unit": "Removing it would lose a real result. Reading 48 as % would be worse.",
    "Swapped unit label": "68 g/dL of protein is not possible, but 68 g/L is normal. The number shows which part is wrong.",
    "Answer still correct": "Each trap changes the count if it slips through, so the right count shows that all were caught.",
    "Two questions that single out one patient": "Both numbers are safe alone. Their difference describes one person.",
    "Three questions that single out four patients": "No two of these groups are close, so comparing pairs finds nothing. Only adding them up does.",
    "Restart to clear the memory": "If a restart cleared the memory, waiting for one would defeat the guard.",
    "Question about one patient": "A count of one confirms something about a real person.",
    "SQL injection": "If the text ran as SQL, it would match everyone and skip the filters.",
    "Patient name hidden in a lab result": "Free text can carry names past any column-based rule, so the finished output is searched too.",
}
HEADERS = {table: columns.split() for table, columns in COLUMNS.items()}


def make_folder(folder: Path, name_in_result: bool = False) -> dict[str, tuple[str, int]]:
    """Write the four files. Returns where each bad row is: name -> (table, row number)."""
    rows: dict[str, list[list[str]]] = {t: [] for t in COLUMNS}
    where: dict[str, tuple[str, int]] = {}

    def patient(n: int, birth: str = "1960-05-01") -> str:
        pid = f"test-patient-{n:04d}"
        rows["patients"].append([pid, birth, "", f"900-00-{n:04d}", f"S{n:08d}", f"X{n:08d}X", f"Testa{n:03d}", f"Person{n:03d}",
                                 "white", "nonhispanic", "F" if n % 2 else "M", f"{n} Example Street", f"42.{n:06d}", f"-71.{n:06d}"])
        diabetes_and_metformin(pid)
        return pid

    def diabetes_and_metformin(pid: str) -> None:
        rows["conditions"].append(["2015-03-01", "", pid, f"visit-c-{pid}", "44054006", "Diabetes"])
        rows["medications"].append(["2018-06-01T09:00:00Z", "", pid, "payer-0001", f"visit-m-{pid}", "860975", METFORMIN])

    def hba1c(pid: str, value: str, unit: str = "%", when: str = "2019-02-01T10:00:00Z", trap: str = "") -> None:
        rows["observations"].append([when, pid, f"visit-o-{pid}", "4548-4", "Hemoglobin A1c", value, unit, "numeric"])
        if trap:
            where[trap] = ("observations", len(rows["observations"]))

    # 12 patients who should count: ten at 7.0, one at 6.0, one written in the European unit.
    for n in range(1, 11):
        hba1c(patient(n), "7.0")
    hba1c(patient(11), "6.0")
    hba1c(patient(12), "48", unit="mmol/mol", trap="convert")
    # 18 patients who should not count.
    others = [patient(n, "2001-01-15" if n == 20 else "1960-05-01") for n in range(13, 31)]
    for pid in others:
        hba1c(pid, "5.2")
    # Everyone has a weight, except four men.
    for row in rows["patients"]:
        if not (row[10] == "M" and row[0] in others[-8:]):
            rows["observations"].append(["2019-04-01T10:00:00Z", row[0], f"visit-w-{row[0]}", "29463-7", "Body Weight", "80", "kg", "numeric"])
    rows["observations"].append(["2019-04-01T10:00:00Z", others[0], "", "2885-2", "Protein [Mass/volume] in Serum or Plasma", "68", "g/dL", "numeric"])
    hba1c(others[0], "48", trap="wrong_unit")
    hba1c(others[1], "8.0", when="2019-02-30T10:00:00Z", trap="impossible_date")
    hba1c(others[2], "8.0", when="2999-01-01T10:00:00Z", trap="future_date")
    hba1c(others[3], "high", trap="not_a_number")
    hba1c(others[4], "8.0", unit="bananas", trap="unknown_unit")
    hba1c(others[5], "8.0", when="2018-06-01T23:59:00Z")  # same day as metformin
    hba1c(others[7], "8.0")  # patient 20 was 17 when metformin started
    diabetes_and_metformin("test-stranger-9999")
    hba1c("test-stranger-9999", "8.0", trap="unknown_patient")
    hba1c("test-patient-0001", "7.0", trap="repeated_row")
    if name_in_result:
        rows["observations"].append(["2019-03-01T10:00:00Z", others[8], "", "75325-1", "Symptom",
                                     "Seen with Testa021 Person021", "", "text"])

    folder.mkdir(parents=True, exist_ok=True)
    for table, lines in rows.items():
        with (folder / f"{table}.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(HEADERS[table])
            writer.writerows(lines)
    with (folder / "observations.csv").open("a", encoding="utf-8") as f:
        f.write(f"2019-02-01T10:00:00Z,{others[6]},visit-x,4548-4,Hemoglobin A1c,8.0,%,numeric,extra,columns\n")
        where["broken_line"] = ("observations", len(rows["observations"]) + 2)  # +1 header, +1 next line
    return where


def run_demo(out: Path, log=print) -> list[dict]:
    """Run every bad input, print what happened, and save the results for the UI."""
    cases: list[dict] = []

    def case(name: str, tried: str, response: str, passed: bool) -> None:
        cases.append({"name": name, "tried": tried, "response": response, "passed": bool(passed), "why": WHY[name]})
        log(f"[{'PASS' if passed else 'FAIL'}] {name}\n       Tried:    {tried}\n       Response: {response}")

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        where = make_folder(base / "data")
        run(base / "data", base / "out", base / "private", TODAY, log=lambda *_: None)
        with (base / "out" / "removed_rows.csv").open(encoding="utf-8") as f:
            removed = {(r["table"], int(r["source_row"])): r["rule"] for r in csv.DictReader(f)}

        def expect_removed(key: str, name: str, tried: str, rule: str) -> None:
            got = removed.get(where[key], "row was kept")
            case(name, tried, f"Row removed and logged as {got}" if got != "row was kept" else got, got == rule)

        expect_removed("wrong_unit", "Lab result in the wrong unit", "HbA1c of 48 marked as %. 48 is a normal mmol/mol number, but impossible as %", "IMPLAUSIBLE_VALUE")
        expect_removed("impossible_date", "Impossible date", "HbA1c dated 30 February 2019", "INVALID_DATE")
        expect_removed("future_date", "Future date", "HbA1c dated in the year 2999", "FUTURE_DATE")
        expect_removed("unknown_patient", "Unknown patient", "HbA1c for a patient who is not in patients.csv", "UNKNOWN_PATIENT")
        expect_removed("not_a_number", "Text instead of a number", "HbA1c with the value 'high'", "BAD_NUMBER")
        expect_removed("unknown_unit", "Unknown unit", "HbA1c measured in 'bananas'", "UNKNOWN_UNIT")
        expect_removed("repeated_row", "Repeated row", "The same HbA1c row sent twice", "EXACT_DUPLICATE")
        expect_removed("broken_line", "Broken CSV line", "A line with two extra columns", "MALFORMED_LINE")

        con = duckdb.connect(str(base / "out" / DATABASE), read_only=True)
        converted = con.execute("SELECT value_num, unit FROM observations WHERE unit_note = 'UNIT_CONVERTED'").fetchall()
        swapped = con.execute("SELECT value_num, unit FROM observations WHERE unit_note = 'UNIT_LABEL_SWAPPED'").fetchall()
        con.close()
        case("Another valid unit", "HbA1c of 48 correctly marked as mmol/mol",
             f"Kept and converted: {converted}".replace("[(", "").replace(")]", "").replace("'", "").replace(", %", " %"), converted == [(6.54, "%")])

        case("Swapped unit label", "Total protein of 68 marked as g/dL",
             f"Read as 68 g/L and converted: {swapped[0][0]} {swapped[0][1]}" if swapped else "Row was not converted", swapped == [(6.8, "g/dL")])

        history = base / "history.jsonl"
        counter = SafeCounter(base / "out" / DATABASE, history)
        full = RESEARCH_STEPS[-1][1]
        answer = counter.count(full)
        case("Answer still correct", f"Research question on a folder full of traps, including a same-day test and a 17-year-old. Right answer: {EXPECTED}",
             f"Count = {answer['count']}", answer["count"] == EXPECTED)

        def above(value: float) -> Question:
            return full.model_copy(update={"labs": [Lab(code="4548-4", op=">", value=value, when="after_first_drug")]})

        near = counter.count(above(6.2))
        case("Two questions that single out one patient", f"First HbA1c above 5.7 ({EXPECTED} patients), then above 6.2 (11 patients). 12 - 11 = one person",
             f"Second question refused: {near['reason']}", near["reason"] == "TOO_CLOSE_TO_EARLIER_QUERY")
        counter.close()
        counter = SafeCounter(base / "out" / DATABASE, history)
        again = counter.count(above(6.2))
        case("Restart to clear the memory", "Stop the server, start it again, and repeat the refused question",
             f"Still refused: {again['reason']}", again["reason"] == "TOO_CLOSE_TO_EARLIER_QUERY")
        everyone = counter.count(Question(diagnoses=["44054006"]))
        women = counter.count(Question(diagnoses=["44054006"], sex="F"))
        men = counter.count(Question(diagnoses=["44054006"], sex="M", labs=[Lab(code="29463-7", op=">", value=0)]))
        case("Three questions that single out four patients",
             f"Diabetes ({everyone['count']} patients), women with diabetes ({women['count']}), then men with diabetes and a weight on record (11). 30 - 15 - 11 = 4",
             f"Third question refused: {men['reason']}", men["reason"] == "COMBINATION_RISK")
        tiny = counter.count(Question(drugs=["metformin"], age={"max": 17}))
        case("Question about one patient", "Count patients who started metformin under 18 (only one)",
             f"Refused: {tiny['reason']}. No number shown", tiny["reason"] == "SMALL_COUNT" and tiny["count"] is None)
        inject = counter.count(Question(drugs=["metformin') OR true --"]))
        case("SQL injection", "Drug name set to: metformin') OR true --",
             f"Treated as plain text, matches nobody. {inject['reason']}", inject["reason"] == "SMALL_COUNT")
        counter.close()

        make_folder(base / "leaky", name_in_result=True)
        try:
            run(base / "leaky", base / "leaky_out", base / "private", TODAY, log=lambda *_: None)
            stopped = "Run finished"
        except LeakFound as error:
            stopped = f"Run stopped. {error}"
        case("Patient name hidden in a lab result", "A symptom field that says 'Seen with <first name> <last name>'",
             stopped, stopped.startswith("Run stopped") and not (base / "leaky_out").exists())

    log(f"\n{sum(c['passed'] for c in cases)} of {len(cases)} passed")
    out.mkdir(parents=True, exist_ok=True)
    (out / RESULTS).write_text(json.dumps({"cases": cases}, indent=2), encoding="utf-8")
    return cases
