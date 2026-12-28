"""Where the published numbers came from: the input files, the rules used, and the evidence behind unit fixes."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .ingest import COLUMNS
from .rules import CONFIG, RULES

MIN_PATIENTS = 10  # the same floor as the API: no summary of a value held by fewer people


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def describe_run(con, data: Path, label: str, rows_read: dict[str, int]) -> dict:
    """The same files and rules always give the same run ID."""
    files = [{"file": f"{table}.csv", "sha256": _sha256(data / f"{table}.csv"), "rows": rows_read[table]} for table in COLUMNS]
    rules = hashlib.sha256(json.dumps([CONFIG, RULES], sort_keys=True).encode()).hexdigest()
    run_id = hashlib.sha256("".join([rules, *(f["sha256"] for f in files)]).encode()).hexdigest()[:12]
    return {"run_id": run_id, "dataset": label, "version": __version__, "rules_sha256": rules,
            "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "files": files, "unit_changes": _unit_changes(con), "swapped_together": _swapped_together(con)}


def _unit_changes(con) -> list[dict]:
    """For every unit that was changed: the numbers before and after, as percentiles. Never a single result."""
    rows = con.execute("""
        SELECT code, mode(description), raw_unit, standard, unit_step, count(*), quantile_cont(number, [0.05, 0.5, 0.95]),
               quantile_cont(value_num, [0.05, 0.5, 0.95]), any_value(lo), any_value(hi)
        FROM kept_observations
        WHERE is_numeric AND unit_step IN ('UNIT_CONVERTED', 'UNIT_LABEL_FIXED', 'UNIT_LABEL_SWAPPED')
        GROUP BY code, raw_unit, standard, unit_step HAVING count(DISTINCT pid) >= ?
        ORDER BY count(*) DESC, code""", [MIN_PATIENTS]).fetchall()
    return [{"code": code, "name": name, "label": label, "unit": unit, "rule": rule, "rows": n,
             "before": [round(v, 2) for v in before], "after": [round(v, 2) for v in after], "possible": [lo, hi],
             "note": CONFIG["labs"].get(code, {}).get("note"),
             "if_label_trusted": _trusting_the_label(code, label, unit, before[1])}
            for code, name, label, unit, rule, n, before, after, lo, hi in rows]


def _trusting_the_label(code: str, label: str, unit: str, median: float) -> float | None:
    """The middle value, had we believed the label. None if that unit cannot be turned into the published one."""
    if label == unit:
        return round(median, 2)
    convert = CONFIG["labs"].get(code, {}).get("convert", {}).get(label)
    return round(median * convert["factor"] + convert["offset"], 2) if convert else None


def _swapped_together(con) -> list[dict]:
    """Two tests from the same blood sample that carry each other's unit label."""
    rows = con.execute("""
        SELECT mode(a.description), mode(b.description), count(*)
        FROM kept_observations a JOIN kept_observations b
          ON a.pid = b.pid AND a.raw_date = b.raw_date AND a.raw_unit = b.unit_true AND b.raw_unit = a.standard
        WHERE a.unit_step = 'UNIT_LABEL_FIXED' AND b.unit_step = 'UNIT_LABEL_SWAPPED'
        GROUP BY a.code, b.code HAVING count(DISTINCT a.pid) >= ?""", [MIN_PATIENTS]).fetchall()
    return [{"first": a, "second": b, "samples": n} for a, b, n in rows]
