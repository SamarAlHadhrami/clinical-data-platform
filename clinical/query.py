"""Safe counting. Callers get a number or a refusal, never a patient."""
import json
import threading
from pathlib import Path
from typing import Literal

import duckdb
from pydantic import BaseModel, ConfigDict, Field, model_validator

MIN_COUNT = 10


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Lab(Strict):
    code: str
    op: Literal[">", ">=", "<", "<=", "="]
    value: float
    when: Literal["any", "before_first_drug", "after_first_drug"] = "any"


class Age(Strict):
    min: int | None = Field(None, ge=0, le=90)
    max: int | None = Field(None, ge=0, le=89)


class Question(Strict):
    """All parts must be true for a patient to be counted."""
    diagnoses: list[str] = Field(default_factory=list, max_length=5)
    drugs: list[str] = Field(default_factory=list, max_length=5)
    labs: list[Lab] = Field(default_factory=list, max_length=5)
    age: Age | None = None
    sex: Literal["F", "M"] | None = None

    @model_validator(mode="after")
    def check(self):
        has_age = self.age and (self.age.min is not None or self.age.max is not None)
        if not (self.diagnoses or self.drugs or self.labs or self.sex or has_age):
            raise ValueError("Choose at least one filter")
        if not self.drugs and (has_age or any(lab.when != "any" for lab in self.labs)):
            raise ValueError("Age and before/after need a drug, because they use its first start date")
        if has_age and self.age.min is not None and self.age.max is not None and self.age.min > self.age.max:
            raise ValueError("Minimum age cannot exceed maximum age")
        return self


RESEARCH_TEXT = ("How many patients aged 18 or over when they started metformin, with type 2 diabetes, "
                 "had at least one HbA1c above 5.7% after their first metformin date?")
RESEARCH_STEPS = [
    ("Have type 2 diabetes", Question(diagnoses=["44054006"])),
    ("... and took metformin", Question(diagnoses=["44054006"], drugs=["metformin"])),
    ("... and were 18 or over at the first metformin", Question(diagnoses=["44054006"], drugs=["metformin"], age=Age(min=18))),
    ("... and had an HbA1c above 5.7% on a later day", Question(
        diagnoses=["44054006"], drugs=["metformin"], age=Age(min=18),
        labs=[Lab(code="4548-4", op=">", value=5.7, when="after_first_drug")])),
]


def find_patients(con, q: Question) -> frozenset[str]:
    """Made-up IDs that match. For use inside this package only. User text goes in as parameters."""
    where, params, first = ["true"], [], ""
    if q.drugs:
        first = """JOIN (SELECT patient_id, min(start_date) AS first_date, arg_min(age_at_start, start_date) AS first_age
                         FROM medications WHERE list_contains(string_split(drug, ' + '), ?)
                         GROUP BY patient_id) f USING (patient_id)"""
        params.append(q.drugs[0].strip().lower())
    for drug in q.drugs[1:]:
        where.append("patient_id IN (SELECT patient_id FROM medications WHERE list_contains(string_split(drug, ' + '), ?))")
        params.append(drug.strip().lower())
    for code in q.diagnoses:
        where.append("patient_id IN (SELECT patient_id FROM conditions WHERE code = ?)")
        params.append(code.strip())
    for lab in q.labs:
        # lab.op can only be one of the five signs allowed above, so it is safe in the SQL text.
        timing = {"any": "", "before_first_drug": "AND o.obs_date < f.first_date",
                  "after_first_drug": "AND o.obs_date > f.first_date"}[lab.when]
        where.append(f"""EXISTS (SELECT 1 FROM observations o WHERE o.patient_id = p.patient_id
                         AND o.code = ? AND o.value_num {lab.op} ? {timing})""")
        params += [lab.code.strip(), lab.value]
    if q.age and q.age.min is not None:
        where.append("f.first_age >= ?")
        params.append(q.age.min)
    if q.age and q.age.max is not None:
        where.append("f.first_age <= ?")
        params.append(q.age.max)
    if q.sex:
        where.append("p.sex = ?")
        params.append(q.sex)
    rows = con.execute(f"SELECT p.patient_id FROM patients p {first} WHERE {' AND '.join(where)}", params).fetchall()
    return frozenset(r[0] for r in rows)


class SafeCounter:
    """Applies the two privacy rules to every question.

    1. No count under 10.
    2. Differencing guard: no answer whose group differs from an answered group by only 1 to 9 people.
       Otherwise 66 minus 65 would describe one person. The past questions are kept in `history`,
       a private file, so a restart does not clear the memory.
    """

    def __init__(self, database: Path, history: Path | None = None):
        self.con = duckdb.connect(str(database), read_only=True)
        self.history = history
        self.lock = threading.Lock()
        everyone = frozenset(r[0] for r in self.con.execute("SELECT patient_id FROM patients").fetchall())
        self.answered = {everyone}  # the total is public, so it counts as already answered
        if history and history.exists():
            for line in history.read_text(encoding="utf-8").splitlines():
                self.answered.add(find_patients(self.con, Question.model_validate_json(line)))

    def count(self, q: Question) -> dict:
        with self.lock:
            group = find_patients(self.con, q)
            if len(group) < MIN_COUNT:
                return _refuse("SMALL_COUNT", f"Fewer than {MIN_COUNT} patients match, so no number is shown.")
            if group not in self.answered:
                if any(len(group ^ old) < MIN_COUNT for old in self.answered):
                    return _refuse("TOO_CLOSE_TO_EARLIER_QUERY",
                                   "This group is almost the same as an earlier one. "
                                   "Comparing the two numbers could reveal a person.")
                if self.history:
                    self.history.parent.mkdir(parents=True, exist_ok=True)
                    with self.history.open("a", encoding="utf-8") as f:
                        f.write(q.model_dump_json() + "\n")
                self.answered.add(group)
            return {"status": "ok", "count": len(group), "reason": None, "message": f"{len(group)} patients match."}

    def research_question(self) -> dict:
        steps = [{"label": label, **self.count(q)} for label, q in RESEARCH_STEPS]
        final = steps[-1]
        return {"question": RESEARCH_TEXT, "status": final["status"], "count": final["count"],
                "message": final["message"],
                "steps": [{k: s[k] for k in ("label", "status", "count")} for s in steps]}

    def catalog(self, kind: str, q: str = "", limit: int = 20) -> list[dict]:
        """Names a researcher can pick from. Anything held by fewer than 10 patients is left out."""
        source = {"diagnosis": "SELECT patient_id, code, name, NULL AS unit FROM conditions",
                  "drug": "SELECT patient_id, unnest(string_split(drug, ' + ')) AS code, code AS name, NULL AS unit FROM medications",
                  "lab": "SELECT patient_id, code, name, unit FROM observations WHERE value_num IS NOT NULL"}[kind]
        name = "code" if kind == "drug" else "any_value(name)"
        with self.lock:
            rows = self.con.execute(f"""
                SELECT code, {name} AS label, any_value(unit) FROM ({source}) GROUP BY code
                HAVING count(DISTINCT patient_id) >= {MIN_COUNT}
                   AND (contains(lower(label), lower(?)) OR contains(lower(code), lower(?)))
                ORDER BY count(DISTINCT patient_id) DESC, code LIMIT ?""", [q, q, limit]).fetchall()
        return [{"code": c, "name": n, "unit": u} for c, n, u in rows]

    def close(self) -> None:
        self.con.close()


def _refuse(reason: str, message: str) -> dict:
    return {"status": "refused", "count": None, "reason": reason, "message": message}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))
