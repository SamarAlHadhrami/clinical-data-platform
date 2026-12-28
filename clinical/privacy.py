"""Made-up IDs, date shifting, and the final search for leaks."""
import hashlib
import hmac
import os
import re
import secrets
from pathlib import Path


class LeakFound(RuntimeError):
    """A real name or ID was found in an output."""


def load_key(private_dir: Path) -> bytes:
    """Use CLINICAL_KEY, or a key file made on the first run. The same key gives the same made-up IDs."""
    if os.environ.get("CLINICAL_KEY"):
        return os.environ["CLINICAL_KEY"].encode()
    path = private_dir / "pseudonym.key"
    if not path.exists():
        private_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32), encoding="ascii")
        path.chmod(0o600)
    return path.read_text(encoding="ascii").strip().encode()


class Pseudonymizer:
    """A keyed hash (HMAC). A plain hash is not enough: all possible SSNs can be tried in minutes."""

    def __init__(self, key: bytes):
        self.key = key

    def _digest(self, kind: str, value: str) -> str:
        return hmac.new(self.key, f"{kind}|{value}".encode(), hashlib.sha256).hexdigest()

    def token(self, kind: str, value: str) -> str:
        return f"{kind}-{self._digest(kind, value)[:16]}"

    def shift_days(self, patient: str) -> int:
        """One secret shift per patient, 1 to 365 days back, so no date lands in the future."""
        return -(1 + int(self._digest("SHIFT", patient)[:12], 16) % 365)


def check_for_leaks(con, files: list[Path]) -> int:
    """Search every text column and output file for real identifiers. Returns how many were searched for."""
    con.execute("""
        CREATE OR REPLACE TEMP TABLE secret AS
        SELECT DISTINCT lower(trim(v)) AS v FROM (
            SELECT unnest([Id, SSN, DRIVERS, PASSPORT, ADDRESS, LAT, LON]) AS v FROM raw_patients
            UNION ALL SELECT ENCOUNTER FROM raw_conditions
            UNION ALL SELECT unnest([PATIENT, ENCOUNTER, PAYER]) FROM raw_medications
            UNION ALL SELECT unnest([PATIENT, ENCOUNTER]) FROM raw_observations
        ) WHERE length(trim(v)) >= 5""")
    names = {(f.lower(), l.lower()) for f, l in
             con.execute("SELECT DISTINCT FIRST, LAST FROM raw_patients").fetchall() if f and l}
    full_names = {f"{f} {l}" for f, l in names}
    # Synthetic names carry digits, so one name alone is safe to search for.
    single_names = {n for pair in names for n in pair if any(c.isdigit() for c in n)}

    def names_in(text: str) -> bool:
        text = text.lower()
        words = re.findall(r"\w+", text)
        return (any(w in single_names for w in words)
                or any(f"{a} {b}" in full_names for a, b in zip(words, words[1:])))

    columns = con.execute("""SELECT table_name, column_name FROM information_schema.columns
                             WHERE table_catalog = 'out' AND data_type = 'VARCHAR'""").fetchall()
    for table, column in columns:
        col = f'out."{table}"."{column}"'
        hits = con.execute(f"""SELECT count(*) FROM (SELECT DISTINCT lower({col}) AS v FROM out."{table}")
                               JOIN secret USING (v)""").fetchone()[0]
        if not hits and not column.endswith("_id"):
            values = con.execute(f'SELECT DISTINCT {col} FROM out."{table}" WHERE {col} IS NOT NULL').fetchall()
            hits = sum(names_in(v) for (v,) in values)
            pieces = {p for (v,) in values for p in re.findall(r"[\w-]{5,}", v.lower())}
            hits += _count_secrets(con, pieces)
        if hits:
            raise LeakFound(f"Real identifiers found in {table}.{column}. Output deleted.")
    for path in files:
        text = path.read_text(encoding="utf-8")
        if names_in(text) or _count_secrets(con, set(re.findall(r"[\w-]{5,}", text.lower()))):
            raise LeakFound(f"Real identifiers found in {path.name}. Output deleted.")
    return con.execute("SELECT count(*) FROM secret").fetchone()[0] + len(full_names) + len(single_names)


def _count_secrets(con, pieces: set[str]) -> int:
    return con.execute("SELECT count(*) FROM secret WHERE v IN (SELECT unnest(?::VARCHAR[]))",
                       [list(pieces)]).fetchone()[0]
