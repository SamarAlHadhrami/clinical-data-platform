"""One run: load, clean, make private, check for leaks, publish."""
import json
import os
import shutil
import time
from datetime import date
from pathlib import Path

import duckdb

from . import ingest, normalize
from .normalize import TEXT_LIMIT
from .privacy import Pseudonymizer, check_for_leaks, load_key
from .provenance import describe_run
from .rules import RULES

DATABASE = "research.duckdb"


def run(data: Path, out: Path, private: Path, today: date | None = None, log=print, label: str = "Local dataset") -> dict:
    """Build the private dataset in `out`. Nothing is published unless every step passes."""
    started = time.time()
    draft = out.with_name(out.name + ".draft")
    shutil.rmtree(draft, ignore_errors=True)
    draft.mkdir(parents=True)
    con = duckdb.connect()  # raw data lives in memory only, never in an output file
    if limit := os.environ.get("CLINICAL_MEMORY_LIMIT"):  # for small servers, such as 256MB
        con.execute("SET memory_limit = ?", [limit])
        con.execute("SET threads = 2")
    try:
        log("1/5 Loading the four files")
        rows_read = ingest.load(con, data)
        log("2/5 Cleaning")
        normalize.clean_all(con, today or date.today())
        log("3/5 Replacing identifiers and shifting dates")
        con.execute(f"ATTACH '{(draft / DATABASE).as_posix()}' AS out")
        _write_private_tables(con, Pseudonymizer(load_key(private)))
        log("4/5 Writing reports")
        report = _write_reports(con, draft, rows_read, describe_run(con, data, label, rows_read))
        log("5/5 Searching outputs for real names and IDs")
        report["identifiers_searched"] = check_for_leaks(con, list(draft.glob("*.csv")) + list(draft.glob("*.json")))
        con.execute("DETACH out")
        out.mkdir(parents=True, exist_ok=True)
        for file in draft.iterdir():
            file.replace(out / file.name)
    finally:
        con.close()
        shutil.rmtree(draft, ignore_errors=True)
    report["seconds"] = round(time.time() - started, 1)
    return report


def _write_private_tables(con, fake: Pseudonymizer) -> None:
    con.create_function("fake_id", fake.token, ["VARCHAR", "VARCHAR"], "VARCHAR")
    con.create_function("shift_days", fake.shift_days, ["VARCHAR"], "INTEGER")
    con.execute("CREATE TABLE person AS SELECT pid, fake_id('P', pid) AS patient_id, shift_days(pid) AS shift FROM kept_patients")
    con.execute("""CREATE TABLE visit AS SELECT encounter, fake_id('E', encounter) AS encounter_id FROM (
                   SELECT encounter FROM kept_conditions UNION SELECT encounter FROM kept_medications
                   UNION SELECT encounter FROM kept_observations) WHERE encounter IS NOT NULL""")
    # Sorted by made-up ID, so row order cannot be matched with the raw files.
    # Ages 90 and over are stored as 90, because very old people are easy to spot.
    con.execute("""
        CREATE TABLE out.patients AS
        SELECT patient_id, fake_id('N', full_name) AS name_id, fake_id('A', address) AS address_id,
               fake_id('S', ssn) AS ssn_id, fake_id('D', drivers) AS drivers_id, fake_id('X', passport) AS passport_id,
               sex, race, ethnicity, death + shift AS death_date
        FROM kept_patients JOIN person USING (pid) ORDER BY patient_id""")
    con.execute("""
        CREATE TABLE out.conditions AS
        SELECT patient_id, encounter_id, code, mode(description) OVER (PARTITION BY code) AS name,
               start_date + shift AS start_date, stop_date + shift AS stop_date,
               least(age_on(birth, start_date), 90) AS age_at_start
        FROM kept_conditions JOIN person USING (pid) LEFT JOIN visit USING (encounter)
        ORDER BY patient_id, start_date, code""")
    con.execute("""
        CREATE TABLE out.medications AS
        SELECT patient_id, encounter_id, code, drug, label AS product,
               start_date + shift AS start_date, stop_date + shift AS stop_date,
               least(age_on(birth, start_date), 90) AS age_at_start
        FROM kept_medications JOIN person USING (pid) LEFT JOIN visit USING (encounter)
        ORDER BY patient_id, start_date, code""")
    con.execute(f"""
        CREATE TABLE out.observations AS
        WITH lab_name AS (SELECT code, mode(description) AS name FROM kept_observations GROUP BY code)
        SELECT patient_id, encounter_id, o.code, lab_name.name, value_num,
               CASE WHEN is_numeric THEN NULL WHEN length(raw_value) > {TEXT_LIMIT} THEN '[removed]' ELSE raw_value END AS value_text,
               CASE WHEN is_numeric THEN standard END AS unit, unit_step AS unit_note,
               obs_date + shift AS obs_date, least(age_on(birth, obs_date), 90) AS age_at_test
        FROM (SELECT * REPLACE (CASE WHEN is_numeric THEN value_num END AS value_num) FROM kept_observations) o
        JOIN person USING (pid) LEFT JOIN visit USING (encounter) LEFT JOIN lab_name ON lab_name.code = o.code
        ORDER BY patient_id, obs_date, o.code""")
    people = con.execute("SELECT count(*), count(DISTINCT patient_id) FROM out.patients").fetchone()
    if people[0] != people[1]:
        raise RuntimeError("Two patients got the same made-up ID")


def _write_reports(con, draft: Path, rows_read: dict[str, int], provenance: dict) -> dict:
    # Row numbers only. A made-up ID beside a raw row number would undo the privacy step.
    # source_row counts data rows (the header is not counted). For MALFORMED_LINE it is the line number in the file.
    con.execute(f"COPY (SELECT tbl AS \"table\", source_row, rule FROM removed ORDER BY 1, 2) TO '{(draft / 'removed_rows.csv').as_posix()}' (HEADER)")
    removed = dict(con.execute("SELECT tbl, count(*) FROM removed GROUP BY 1").fetchall())
    tables = []
    for table, read in rows_read.items():
        kept = con.execute(f"SELECT count(*) FROM out.{table}").fetchone()[0]
        if read != kept + removed.get(table, 0):
            raise RuntimeError(f"{table}: {read} rows read, but only {kept + removed.get(table, 0)} accounted for")
        tables.append({"table": table, "read": read, "kept": kept, "removed": read - kept})
    counts = con.execute("""SELECT tbl, rule, count(*) FROM removed GROUP BY ALL
                            UNION ALL SELECT tbl, rule, n FROM noted WHERE n > 0 ORDER BY 1, 3 DESC""").fetchall()
    rules = [{"table": t, "rule": r, "action": RULES[r][0], "rows": int(n), "why": RULES[r][1]} for t, r, n in counts]
    patients = next(t["kept"] for t in tables if t["table"] == "patients")
    report = {"patients": patients, "tables": tables, "rules": rules, "provenance": provenance}
    (draft / "quality_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
