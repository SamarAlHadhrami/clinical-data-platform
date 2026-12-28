"""Make a folder of invented patients, with the same layout as the official data and the same kinds of faults.

Used by the hosted demo and by the tests. The right answer to the research question is worked out here from the
invented life stories, before any fault is added, so it is a third opinion that shares no code with the pipeline.
"""
import csv
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from .ingest import COLUMNS

LABEL = "Invented demo patients (not the official data)"
LAST_DAY = date(2025, 6, 30)
DIABETES = ("44054006", "Diabetes")
CONDITIONS = [("59621000", "Hypertension"), ("55822004", "Hyperlipidemia"), ("15777000", "Prediabetes"),
              ("271737000", "Anemia (disorder)"), ("10509002", "Acute bronchitis (disorder)"), ("53741008", "Coronary Heart Disease")]
METFORMIN = [("860975", "24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet"),
             ("861007", "Metformin hydrochloride 500 MG Oral Tablet"), ("860999", "Glucophage 500 MG Oral Tablet"),
             ("861769", "Metformin hydrochloride 500 MG / sitagliptin 50 MG Oral Tablet")]
DRUGS = [("314076", "lisinopril 10 MG Oral Tablet"), ("312961", "Simvastatin 20 MG Oral Tablet"),
         ("308136", "amLODIPine 2.5 MG Oral Tablet"), ("310965", "Ibuprofen 200 MG Oral Tablet"),
         ("243670", "Aspirin 81 MG Oral Tablet"), ("313782", "Acetaminophen 325 MG Oral Tablet")]
# code, name, unit written in the file, lowest, highest, decimals
PANEL = [("8480-6", "Systolic Blood Pressure", "mm[Hg]", 100, 170, 0), ("8462-4", "Diastolic Blood Pressure", "mm[Hg]", 60, 100, 0),
         ("2339-0", "Glucose", "mg/dL", 70, 190, 1), ("2085-9", "High Density Lipoprotein Cholesterol", "mg/dL", 32, 79, 1),
         ("1751-7", "Albumin [Mass/volume] in Serum or Plasma", "g/dL", 3.6, 5.2, 1),
         ("2885-2", "Protein [Mass/volume] in Serum or Plasma", "g/dL", 61, 79, 1),  # really g/L: the official data's fault
         ("10834-0", "Globulin [Mass/volume] in Serum by calculation", "g/L", 2.1, 3.4, 1),  # really g/dL
         ("33914-3", "Glomerular filtration rate/1.73 sq M.predicted", "mL/min", 45, 120, 1)]
HBA1C = ("4548-4", "Hemoglobin A1c/Hemoglobin.total in Blood")


@dataclass
class Truth:
    """What a correct pipeline must find."""
    answer: int = 0
    removed: dict[str, int] = field(default_factory=dict)  # rule -> rows


def make_sample(folder: Path, seed: int, patients: int = 900) -> Truth:
    return _Writer(random.Random(seed), patients).write(folder)


def _years_between(born: date, day: date) -> int:
    birthday_passed = (day.month, day.day) >= (born.month, born.day)
    return day.year - born.year - (not birthday_passed)


class _Writer:
    def __init__(self, rng: random.Random, patients: int):
        self.rng, self.size = rng, patients
        self.rows: dict[str, list[list[str]]] = {table: [] for table in COLUMNS}
        self.truth = Truth()
        self.visits = 0
        # Fixed small groups, so the privacy demonstrations have something to protect.
        self.just_above = 4  # best later HbA1c is exactly 5.8
        self.very_high = 5   # a later HbA1c above 7
        self.no_pressure = 4  # men with diabetes and no blood pressure reading

    def write(self, folder: Path) -> Truth:
        for n in range(1, self.size + 1):
            self._life(n)
        self._add_faults()
        folder.mkdir(parents=True, exist_ok=True)
        for table, rows in self.rows.items():
            with (folder / f"{table}.csv").open("w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(COLUMNS[table].split())
                writer.writerows(rows)
                if table == "observations":
                    f.write("2020-01-01T08:00:00Z,broken,line,with,too,many,columns,in,it,here\n")
        self.truth.removed["MALFORMED_LINE"] = 1
        return self.truth

    def _day(self, first: date, last: date) -> date:
        return first + timedelta(days=self.rng.randint(0, max(0, (last - first).days)))

    def _time(self, day: date) -> str:
        return f"{day}T{self.rng.randint(0, 23):02d}:{self.rng.randint(0, 59):02d}:00Z"

    def _visit(self) -> str:
        self.visits += 1
        return f"demo-visit-{self.visits:07d}"

    def _observe(self, pid: str, when: str, code: str, name: str, value, unit: str, kind: str = "numeric") -> list[str]:
        row = [when, pid, self._visit(), code, name, str(value), unit, kind]
        self.rows["observations"].append(row)
        return row

    def _life(self, n: int) -> None:
        rng, pid = self.rng, f"demo-patient-{n:05d}"
        born = self._day(date(1935, 1, 1), date(2003, 12, 31))
        if n % 40 == 0:
            born = date(1960, 2, 29)
        male, diabetes = rng.random() < 0.5, rng.random() < 0.5
        self.rows["patients"].append([pid, str(born), "", f"900-{n // 10000:02d}-{n % 10000:04d}", f"S9{n:07d}", f"X9{n:07d}X",
                                      f"Demo{n:05d}", f"Invented{n:05d}", rng.choice(["white", "black", "asian"]), "nonhispanic",
                                      "M" if male else "F", f"{n} Nowhere Road", f"10.{n:06d}", f"-20.{n:06d}"])
        start = date(2010, 1, 1)
        for code, name in ([DIABETES] if diabetes else []) + rng.sample(CONDITIONS, 2):
            first = self._day(start, LAST_DAY)
            stop = str(first + timedelta(days=30)) if rng.random() < 0.3 else ""
            self.rows["conditions"].append([str(first), stop, pid, self._visit(), code, name])
        for code, label in rng.sample(DRUGS, 2):
            self._prescribe(pid, self._day(start, LAST_DAY), code, label)
        self._panels(pid, start, skip_pressure=male and diabetes and self._use("no_pressure"))
        self._diabetes_care(pid, born, diabetes)

    def _prescribe(self, pid: str, day: date, code: str, label: str) -> None:
        stop = self._time(day + timedelta(days=90)) if self.rng.random() < 0.7 else ""
        self.rows["medications"].append([self._time(day), stop, pid, "demo-payer-1", self._visit(), code, label])

    def _use(self, group: str) -> bool:
        left = getattr(self, group)
        setattr(self, group, max(0, left - 1))
        return left > 0

    def _panels(self, pid: str, start: date, skip_pressure: bool) -> None:
        for _ in range(self.rng.randint(1, 3)):
            when = self._time(self._day(start, LAST_DAY))
            for code, name, unit, low, high, digits in PANEL:
                if not (skip_pressure and code in ("8480-6", "8462-4")):
                    self._observe(pid, when, code, name, round(self.rng.uniform(low, high), digits), unit)

    def _diabetes_care(self, pid: str, born: date, diabetes: bool) -> None:
        """Metformin and HbA1c. This is where the right answer comes from."""
        rng = self.rng
        first = self._day(date(2012, 1, 1), date(2022, 12, 31))
        if rng.random() < 0.12:  # around the 18th birthday, one day either side
            first = date(born.year + 18, born.month, min(born.day, 28)) + timedelta(days=rng.randint(-1, 1))
            first = min(max(first, date(1990, 1, 1)), date(2022, 12, 31))
        takes = rng.random() < (0.8 if diabetes else 0.15)
        if takes:
            for later in sorted([0, *(rng.randint(1, 700) for _ in range(rng.randint(0, 2)))]):
                self._prescribe(pid, first + timedelta(days=later), *rng.choice(METFORMIN))
        eligible = diabetes and takes and _years_between(born, first) >= 18
        # A high result before, or on the same day as, the first prescription must not count.
        self._hba1c(pid, first - timedelta(days=rng.randint(1, 200)), rng.uniform(5.9, 6.9))
        if rng.random() < 0.3:
            self._hba1c(pid, first, rng.uniform(5.9, 6.9))
        if eligible and self._use("just_above"):
            later = [5.8]
        elif eligible and self._use("very_high"):
            later = [rng.uniform(7.2, 9.0)]
        elif rng.random() < 0.55:
            later = [rng.uniform(5.9, 6.9), rng.uniform(4.5, 5.6)]
        else:
            later = [5.7] if rng.random() < 0.2 else [rng.uniform(4.5, 5.6)]  # 5.7 is not above 5.7
        for value in later:
            self._hba1c(pid, first + timedelta(days=rng.randint(1, 800)), value)
        self.truth.answer += eligible and any(round(v, 1) > 5.7 for v in later)

    def _hba1c(self, pid: str, day: date, value: float) -> None:
        value = round(value, 1)
        if self.rng.random() < 0.15 and abs(value - 5.7) > 0.3 and value < 6.8:  # some laboratories report mmol/mol
            self._observe(pid, self._time(day), *HBA1C, round((value - 2.152) / 0.09148), "mmol/mol")
        else:
            self._observe(pid, self._time(day), *HBA1C, value, "%")

    def _add_faults(self) -> None:
        """Bad rows that would change the answer if they were kept."""
        rng, rows, removed = self.rng, self.rows["observations"], self.truth.removed

        def bad(rule: str, count: int, when="2024-03-01T08:00:00Z", value="8.0", unit="%", stranger=False) -> None:
            for _ in range(count):
                pid = f"demo-stranger-{rng.randint(1, 99999):05d}" if stranger else f"demo-patient-{rng.randint(1, self.size):05d}"
                self._observe(pid, when, *HBA1C, value, unit)
            removed[rule] = removed.get(rule, 0) + count

        originals = rng.sample(rows, 40)
        rows.extend(list(row) for row in originals)
        removed["EXACT_DUPLICATE"] = 40
        for row in rng.sample([r for r in rows[:-40] if r not in originals], 12):  # same result, sent again by another visit
            rows.append([*row[:2], self._visit(), *row[3:]])
        removed["REPEATED_RESULT"] = 12
        bad("INVALID_DATE", 6, when="2024-02-30T08:00:00Z")
        bad("FUTURE_DATE", 4, when="2999-01-01T08:00:00Z")
        bad("UNKNOWN_PATIENT", 9, stranger=True)
        bad("BAD_NUMBER", 5, value="high")
        bad("UNKNOWN_UNIT", 3, unit="bananas")
        bad("MISSING_UNIT", 4, unit="")
        bad("IMPLAUSIBLE_VALUE", 7, value="48")
        for i in rng.sample(range(len(self.rows["medications"])), 8):  # stop date before the start
            if "metformin" not in self.rows["medications"][i][6].lower():
                self.rows["medications"][i][1] = "2001-01-01T00:00:00Z"
        for n in rng.sample(range(1, self.size + 1), 15):
            self._observe(f"demo-patient-{n:05d}", "2023-05-01T08:00:00Z", "11524-6", "EKG study", "0.1 0.2 " * 60, "", "text")
        rng.shuffle(rows)
