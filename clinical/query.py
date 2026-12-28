"""Safe counting. Callers get a number or a refusal, never a patient."""
import json
import os
import threading
from pathlib import Path
from typing import Annotated, Literal

import duckdb
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .guard import MAX_GROUPS, MIN_COUNT, DisclosureGuard

Code = Annotated[str, Field(min_length=1, max_length=120)]
MESSAGES = {
    "SMALL_COUNT": f"Fewer than {MIN_COUNT} patients match, so no number is shown.",
    "TOO_CLOSE_TO_EARLIER_QUERY": "This group is almost the same as an earlier one. "
                                  "Comparing the two numbers could reveal a person.",
    "COMBINATION_RISK": "Added to or subtracted from earlier answers, this number could reveal a small group.",
    "QUESTION_BUDGET_SPENT": "This dataset has answered as many different questions as it safely can.",
}
AGE_BANDS = [("Under 45", None, 44), ("45 to 64", 45, 64), ("65 or over", 65, None)]


class HistoryDamaged(ValueError):
    """The record of past questions cannot be read, so it is not safe to answer new ones."""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Lab(Strict):
    code: Code
    op: Literal[">", ">=", "<", "<=", "="]
    value: float = Field(ge=-1e9, le=1e9)
    when: Literal["any", "before_first_drug", "after_first_drug"] = "any"


class Age(Strict):
    min: int | None = Field(None, ge=0, le=90)
    max: int | None = Field(None, ge=0, le=89)


class Question(Strict):
    """All parts must be true for a patient to be counted."""
    diagnoses: list[Code] = Field(default_factory=list, max_length=5)
    drugs: list[Code] = Field(default_factory=list, max_length=5)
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
        if has_age and None not in (self.age.min, self.age.max) and self.age.min > self.age.max:
            raise ValueError("The lowest age is above the highest age")
        return self


class Comparison(Strict):
    """Split one cohort into parts. Either every part is safe to show, or nothing is shown."""
    question: Question
    by: Literal["sex", "age_band"]

    @model_validator(mode="after")
    def check(self):
        if self.by == "sex" and self.question.sex:
            raise ValueError("Remove the sex filter to compare by sex")
        if self.by == "age_band" and (not self.question.drugs or self.question.age):
            raise ValueError("Comparing by age needs a drug and no age filter")
        return self

    def parts(self) -> list[tuple[str, Question]]:
        if self.by == "sex":
            return [(label, self.question.model_copy(update={"sex": sex})) for label, sex in (("Female", "F"), ("Male", "M"))]
        return [(label, self.question.model_copy(update={"age": Age(min=low, max=high)})) for label, low, high in AGE_BANDS]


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
    """Answers questions, if the disclosure guard allows it.

    Every answered question is written to `history`, a private file, before its number is returned.
    A restart reads the file again, so it does not clear the memory. Use one server process per dataset.
    """

    def __init__(self, database: Path, history: Path | None = None, max_groups: int = MAX_GROUPS):
        self.con = duckdb.connect(str(database), read_only=True)
        self.history = history
        self.history_read = 0  # bytes of the file already in memory
        self.lock = threading.Lock()
        everyone = frozenset(r[0] for r in self.con.execute("SELECT patient_id FROM patients").fetchall())
        self.guard = DisclosureGuard(everyone, max_groups)
        self._read_history()

    def count(self, q: Question) -> dict:
        sizes, reason = self._answer([q])
        if reason:
            return _refuse(reason)
        return {"status": "ok", "count": sizes[0], "reason": None, "message": f"{sizes[0]} patients match."}

    def compare(self, comparison: Comparison) -> dict:
        """All parts are checked together. Showing only the safe ones would let the rest be subtracted out."""
        parts = comparison.parts()
        sizes, reason = self._answer([comparison.question, *(q for _, q in parts)])
        if reason:
            return {**_refuse(reason), "message": "At least one part is not safe to show, so the whole comparison is "
                    "withheld. " + MESSAGES[reason], "parts": []}
        return {"status": "ok", "count": sizes[0], "reason": None, "message": f"{sizes[0]} patients compared.",
                "parts": [{"label": label, "count": n} for (label, _), n in zip(parts, sizes[1:])]}

    def _answer(self, questions: list[Question]) -> tuple[list[int], str | None]:
        """The sizes of all groups, or the reason why none of them can be given."""
        with self.lock:
            self._read_history()
            groups = [find_patients(self.con, q) for q in questions]
            if reason := self.guard.refusal(groups):
                return [], reason
            new = {group: q for q, group in zip(questions, groups) if group not in self.guard.answered}
            self._write_history(list(new.values()))
            for group in new:
                self.guard.record(group)
            return [len(group) for group in groups], None

    def _read_history(self) -> None:
        """Load questions added since the last read. A last line with no line end was never answered, so skip it."""
        if not self.history or not self.history.exists():
            return
        with self.history.open("rb") as f:
            f.seek(self.history_read)
            new = f.read()
        new = new[:new.rfind(b"\n") + 1]
        for line in new.splitlines():
            try:
                self.guard.record(find_patients(self.con, Question.model_validate_json(line)))
            except ValidationError as error:
                raise HistoryDamaged(f"{self.history} has a line that is not a question") from error
        self.history_read += len(new)

    def _write_history(self, questions: list[Question]) -> None:
        """Safely on disk before any number is returned."""
        if not self.history or not questions:
            return
        self.history.parent.mkdir(parents=True, exist_ok=True)
        self.history.touch()
        with self.history.open("r+b") as f:
            f.truncate(self.history_read)  # drops a half-written last line
            f.seek(self.history_read)
            f.write(b"".join(q.model_dump_json().encode() + b"\n" for q in questions))
            f.flush()
            os.fsync(f.fileno())
            self.history_read = f.tell()

    def research_question(self) -> dict:
        steps = [{"label": label, **self.count(q)} for label, q in RESEARCH_STEPS]
        final = steps[-1]
        return {"question": RESEARCH_TEXT, "status": final["status"], "count": final["count"],
                "message": final["message"],
                "steps": [{k: s[k] for k in ("label", "status", "count")} for s in steps]}

    def catalog(self, kind: str, q: str = "", limit: int = 20) -> list[dict]:
        """Names a researcher can pick from. Anything held by fewer than 10 patients is left out.

        Best text match first. Then common items first, but only roughly (each step is twice as many patients),
        because an exact order would reveal which of two groups is larger.
        """
        source = {"diagnosis": "SELECT patient_id, code, name, NULL AS unit FROM conditions",
                  "drug": "SELECT patient_id, unnest(string_split(drug, ' + ')) AS code, code AS name, NULL AS unit FROM medications",
                  "lab": "SELECT patient_id, code, name, unit FROM observations WHERE value_num IS NOT NULL"}[kind]
        name = "code" if kind == "drug" else "any_value(name)"
        with self.lock:
            rows = self.con.execute(f"""
                SELECT code, {name} AS label, any_value(unit) FROM ({source}) GROUP BY code
                HAVING count(DISTINCT patient_id) >= {MIN_COUNT}
                   AND (contains(lower(label), lower(?)) OR contains(lower(code), lower(?)))
                ORDER BY CASE WHEN lower(label) = lower(?) OR lower(code) = lower(?) THEN 0
                              WHEN starts_with(lower(label), lower(?)) THEN 1 ELSE 2 END,
                         floor(log2(count(DISTINCT patient_id))) DESC, label, code LIMIT ?""", [*[q] * 5, limit]).fetchall()
        return [{"code": c, "name": n, "unit": u} for c, n, u in rows]

    def close(self) -> None:
        self.con.close()


def _refuse(reason: str) -> dict:
    return {"status": "refused", "count": None, "reason": reason, "message": MESSAGES[reason]}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))
