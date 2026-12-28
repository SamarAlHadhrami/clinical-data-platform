"""Correctness on folders the pipeline has never seen, where the right answer is known in advance."""
from datetime import timedelta

import duckdb
import pytest

from clinical.pipeline import DATABASE, run
from clinical.query import SafeCounter
from clinical.sample import LAST_DAY, make_sample

TODAY = LAST_DAY + timedelta(days=100)


def build(base, seed, patients=300, private="private", out="out"):
    truth = make_sample(base / "data", seed, patients)
    return truth, run(base / "data", base / out, base / private, TODAY, log=lambda *_: None)


def answer(base, out="out"):
    counter = SafeCounter(base / out / DATABASE)
    try:
        return counter.research_question()["count"]
    finally:
        counter.close()


@pytest.mark.parametrize("seed", range(8))
def test_answer_and_every_removed_row_match_the_truth(tmp_path, seed):
    truth, report = build(tmp_path, seed)
    removed = {}
    for rule in report["rules"]:
        if rule["action"] == "removed":
            removed[rule["rule"]] = removed.get(rule["rule"], 0) + rule["rows"]
    assert removed == truth.removed
    assert answer(tmp_path) == truth.answer


def test_the_answers_differ_between_folders(tmp_path):
    """Proof that no answer is written into the code."""
    assert len({make_sample(tmp_path / str(seed), seed, 300).answer for seed in range(5)}) > 2


def test_date_shift_keeps_gaps_ages_and_the_answer(tmp_path):
    truth, _ = build(tmp_path, 21)
    run(tmp_path / "data", tmp_path / "out2", tmp_path / "other_key", TODAY, log=lambda *_: None)
    assert answer(tmp_path) == answer(tmp_path, "out2") == truth.answer
    con = duckdb.connect()
    for name in ("out", "out2"):
        con.execute(f"ATTACH '{(tmp_path / name / DATABASE).as_posix()}' AS {name} (READ_ONLY)")
    # The IDs differ, so compare what does not depend on them: gaps between events, and ages.
    same = """SELECT o.obs_date - m.start_date AS gap, m.age_at_start, o.age_at_test, o.value_num
              FROM {0}.medications m JOIN {0}.observations o USING (patient_id) WHERE m.drug LIKE '%metformin%' ORDER BY ALL"""
    assert con.execute(same.format("out")).fetchall() == con.execute(same.format("out2")).fetchall()
    dates = "SELECT obs_date FROM {0}.observations ORDER BY ALL"
    assert con.execute(dates.format("out")).fetchall() != con.execute(dates.format("out2")).fetchall()
    con.close()


def test_swapped_unit_labels_are_repaired_with_evidence(tmp_path):
    _, report = build(tmp_path, 5)
    con = duckdb.connect(str(tmp_path / "out" / DATABASE), read_only=True)
    low, high, units = con.execute("SELECT min(value_num), max(value_num), list(DISTINCT unit) FROM observations WHERE code = '2885-2'").fetchone()
    con.close()
    assert 1 <= low <= high <= 15 and units == ["g/dL"]
    provenance = report["provenance"]
    assert {c["rule"] for c in provenance["unit_changes"]} == {"UNIT_LABEL_FIXED", "UNIT_LABEL_SWAPPED", "UNIT_CONVERTED"}
    assert provenance["swapped_together"][0]["samples"] > 0


def test_same_input_gives_the_same_run_id(tmp_path):
    _, first = build(tmp_path, 3)
    second = run(tmp_path / "data", tmp_path / "again", tmp_path / "private", TODAY, log=lambda *_: None)
    assert first["provenance"]["run_id"] == second["provenance"]["run_id"]
    (tmp_path / "data" / "conditions.csv").open("a").write("\n")
    third = run(tmp_path / "data", tmp_path / "again", tmp_path / "private", TODAY, log=lambda *_: None)
    assert first["provenance"]["run_id"] != third["provenance"]["run_id"]


@pytest.mark.parametrize("extra", [b"\n", b"\r\n", b"\n\r\n\n"])
@pytest.mark.parametrize("table", ["patients", "conditions", "medications", "observations"])
def test_blank_lines_and_mixed_line_ends(tmp_path, table, extra):
    """A blank Unix line inside a Windows file once stopped the load on Linux."""
    truth = make_sample(tmp_path / "data", 11, 150)
    path = tmp_path / "data" / f"{table}.csv"
    header, rest = path.read_bytes().split(b"\n", 1)
    path.write_bytes(header + b"\n" + extra + rest + extra)
    run(tmp_path / "data", tmp_path / "out", tmp_path / "private", TODAY, log=lambda *_: None)
    assert answer(tmp_path) == truth.answer
