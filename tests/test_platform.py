import json
import re
from datetime import date

import duckdb
import pytest
from fastapi.testclient import TestClient

from clinical.api import create_app
from clinical.badinputs import EXPECTED, TODAY, make_folder, run_demo
from clinical.drugs import generic_name
from clinical.ingest import BadFolder
from clinical.pipeline import DATABASE, run
from clinical.privacy import Pseudonymizer
from clinical.query import RESEARCH_STEPS, Question, SafeCounter

QUIET = {"today": TODAY, "log": lambda *_: None}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("built")
    make_folder(base / "data")
    run(base / "data", base / "out", base / "private", **QUIET)
    return base


def rows(base, sql, out="out"):
    con = duckdb.connect(str(base / out / DATABASE), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_every_bad_input_is_handled(tmp_path):
    failed = [c for c in run_demo(tmp_path / "out", log=lambda *_: None) if not c["passed"]]
    assert failed == []


@pytest.mark.parametrize("label, expected", [
    ("24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet", "metformin"),
    ("Acetaminophen 325 MG / oxyCODONE Hydrochloride 5 MG Oral Tablet", "acetaminophen + oxycodone"),
    ("Acetaminophen/Hydrocodone", "acetaminophen + hydrocodone"),
    ("NDA020503 200 ACTUAT Albuterol 0.09 MG/ACTUAT Metered Dose Inhaler", "albuterol"),
    ("Insulin Lispro 100 UNT/ML Injectable Solution [Humalog]", "insulin lispro"),
    ("ferrous sulfate 325 MG Oral Tablet", "ferrous sulfate"),
    ("Mirena 52 MG Intrauterine System", "levonorgestrel"),
])
def test_generic_names(label, expected):
    assert generic_name(label) == expected


def test_every_row_is_accounted_for(built):
    report = json.loads((built / "out" / "quality_report.json").read_text())
    logged = (built / "out" / "removed_rows.csv").read_text().splitlines()[1:]
    assert all(t["read"] == t["kept"] + t["removed"] for t in report["tables"])
    assert len(logged) == sum(t["removed"] for t in report["tables"])


def test_dates_move_but_the_answer_and_gaps_do_not(built):
    """Another key gives other IDs and other shifts. The answer and the days between events must match."""
    run(built / "data", built / "out2", built / "private2", **QUIET)
    gaps = """SELECT m.start_date - c.start_date FROM medications m JOIN conditions c USING (patient_id)"""
    assert sorted(rows(built, gaps)) == sorted(rows(built, gaps, "out2"))
    dates = "SELECT start_date FROM medications"
    assert sorted(rows(built, dates)) != sorted(rows(built, dates, "out2"))
    for out in ("out", "out2"):
        counter = SafeCounter(built / out / DATABASE)
        assert counter.count(RESEARCH_STEPS[-1][1])["count"] == EXPECTED
        counter.close()


def test_one_shift_per_patient_across_all_files(built):
    shifts = rows(built, """SELECT DISTINCT patient_id, start_date - DATE '2015-03-01' FROM conditions
                            UNION SELECT DISTINCT patient_id, start_date - DATE '2018-06-01' FROM medications""")
    assert len(shifts) == 30 and all(-365 <= s <= -1 for _, s in shifts)


def test_fake_ids_are_stable_and_keyed():
    a, b = Pseudonymizer(b"one"), Pseudonymizer(b"two")
    assert a.token("P", "x") == a.token("P", "x")
    assert a.token("P", "x") != b.token("P", "x")
    assert a.token("P", "x")[2:] != a.token("S", "x")[2:]


def test_no_raw_identifier_in_outputs(built):
    text = "\n".join(str(r) for t in ("patients", "conditions", "medications", "observations")
                     for r in rows(built, f"SELECT * FROM {t}"))
    text += "".join(p.read_text() for p in (built / "out").glob("*.*") if p.suffix in (".csv", ".json"))
    assert not re.search(r"test-patient|Testa\d|Person\d|900-00-|Example Street|visit-", text)


def test_missing_file_gives_a_clear_error(tmp_path):
    with pytest.raises(BadFolder, match="patients.csv not found"):
        run(tmp_path, tmp_path / "out", tmp_path / "private", **QUIET)
    assert not (tmp_path / "out").exists()


def test_age_counts_whole_birthdays(built):
    con = duckdb.connect()
    from clinical.normalize import prepare
    prepare(con, TODAY)
    ages = con.execute("""SELECT age_on(DATE '2000-06-15', DATE '2018-06-14'), age_on(DATE '2000-06-15', DATE '2018-06-15'),
                                 calendar('2019-02-30'), calendar('03/04/2019'), calendar('2019-03-04T23:59:59Z')""").fetchone()
    assert ages == (17, 18, None, None, date(2019, 3, 4))


def test_guard_remembers_after_restart(built, tmp_path):
    history = tmp_path / "history.jsonl"
    first = RESEARCH_STEPS[-1][1]
    near = Question.model_validate({**first.model_dump(), "labs": [{**first.labs[0].model_dump(), "value": 6.2}]})
    counter = SafeCounter(built / "out" / DATABASE, history)
    assert counter.count(first)["status"] == "ok"
    counter.close()
    counter = SafeCounter(built / "out" / DATABASE, history)
    assert counter.count(near)["reason"] == "TOO_CLOSE_TO_EARLIER_QUERY"
    assert counter.count(first)["count"] == EXPECTED  # the same question again is fine
    counter.close()


def test_api_matches_the_contract(built, tmp_path):
    with TestClient(create_app(built / "out", tmp_path, frontend=tmp_path)) as api:
        assert api.get("/api/health").json() == {"status": "ok", "dataset_ready": True}
        assert api.get("/api/summary").json()["patients"] == 30
        assert {"table", "rule", "action", "rows", "why"} == set(api.get("/api/quality").json()["rules"][0])
        assert api.get("/api/research-question").json()["count"] == EXPECTED
        assert api.get("/api/catalog", params={"kind": "drug", "q": "met"}).json()["items"][0]["code"] == "metformin"
        ok = api.post("/api/count", json={"drugs": ["metformin"]}).json()
        assert ok == {"status": "ok", "count": 30, "reason": None, "message": "30 patients match."}
        assert api.post("/api/count", json={}).status_code == 422
        assert api.post("/api/count", json={"drugs": ["metformin"], "age": {"min": 50, "max": 30}}).status_code == 422
        rejected = api.post("/api/count", json={"private_field": "private_value"})
        assert rejected.status_code == 422
        assert "private_field" not in rejected.text and "private_value" not in rejected.text
        assert api.post("/api/count", json={"age": {"min": 18}}).status_code == 422
        assert api.post("/api/count", json={"labs": [{"code": "x", "op": "; DROP", "value": 1}]}).status_code == 422
        assert all(c["passed"] for c in api.get("/api/bad-inputs").json()["cases"])


def test_unclosed_quote_stops_the_run(tmp_path):
    """It would swallow the lines after it, so stopping is safer than losing rows in silence."""
    make_folder(tmp_path / "data")
    path = tmp_path / "data" / "conditions.csv"
    lines = path.read_bytes().split(b"\r\n")
    lines[5] = lines[5].replace(b"Diabetes", b'"Diabetes')
    path.write_bytes(b"\r\n".join(lines))
    with pytest.raises(BadFolder, match="unclosed quote"):
        run(tmp_path / "data", tmp_path / "out", tmp_path / "private", **QUIET)
