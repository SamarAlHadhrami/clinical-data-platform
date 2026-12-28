"""Read the four CSV files as plain text. Nothing is guessed or changed here."""
import csv
import tempfile
from pathlib import Path

COLUMNS = {
    "patients": "Id BIRTHDATE DEATHDATE SSN DRIVERS PASSPORT FIRST LAST RACE ETHNICITY GENDER ADDRESS LAT LON",
    "conditions": "START STOP PATIENT ENCOUNTER CODE DESCRIPTION",
    "medications": "START STOP PATIENT PAYER ENCOUNTER CODE DESCRIPTION",
    "observations": "DATE PATIENT ENCOUNTER CODE DESCRIPTION VALUE UNITS TYPE",
}


class BadFolder(ValueError):
    """The data folder cannot be read safely."""


def load(con, folder: Path) -> dict[str, int]:
    """Create raw_<table> for each file and log broken lines. Returns rows read per table."""
    con.execute("CREATE TABLE removed (tbl VARCHAR, source_row BIGINT, rule VARCHAR)")
    return {table: _load_file(con, folder / f"{table}.csv", table) for table in COLUMNS}


def _load_file(con, path: Path, table: str) -> int:
    if not path.is_file():
        raise BadFolder(f"{path.name} not found in {path.parent}")
    with path.open(newline="", encoding="utf-8-sig", errors="replace") as f:
        header = next(csv.reader(f), [])
    missing = set(COLUMNS[table].split()) - set(header)
    if missing:
        raise BadFolder(f"{path.name} is missing columns: {', '.join(sorted(missing))}")

    lines, mixed_ends = _count_lines(path)
    if mixed_ends:  # these make DuckDB stop, so read a tidy temporary copy
        with tempfile.TemporaryDirectory() as tmp:
            tidy = Path(tmp) / path.name
            with path.open("rb") as source, tidy.open("wb") as target:
                target.writelines(line.replace(b"\r\n", b"\n") for line in source)
            _read(con, tidy, table, header)
    else:
        _read(con, path, table, header)

    # For a broken line we log its line number. Its text is not kept, as it may hold a name.
    con.execute(f"INSERT INTO removed SELECT DISTINCT '{table}', line, 'MALFORMED_LINE' FROM bad_{table}")
    good = con.execute(f"SELECT count(*) FROM raw_{table}").fetchone()[0]
    broken = con.execute("SELECT count(*) FROM removed WHERE tbl = ?", [table]).fetchone()[0]
    _check_nothing_vanished(con, path, table, header, lines - 1 - good - broken)
    return good + broken


def _count_lines(path: Path) -> tuple[int, bool]:
    """Lines that hold text, and whether Windows and Unix line ends are mixed. Blank lines count for the second."""
    lines, ends = 0, set()
    with path.open("rb") as f:
        for line in f:
            lines += bool(line.strip())
            if line.endswith(b"\n"):
                ends.add(line.endswith(b"\r\n"))
    return lines, len(ends) == 2


def _read(con, path: Path, table: str, header: list[str]) -> None:
    # We name every column ourselves. If DuckDB guesses the layout, one broken line can confuse it.
    layout = ", ".join("'{}': 'VARCHAR'".format(name.replace("'", "''")) for name in header)
    con.execute(f"""
        CREATE TABLE raw_{table} AS
        SELECT row_number() OVER () AS source_row, *
        FROM read_csv(?, auto_detect = false, columns = {{{layout}}}, header = true,
                      delim = ',', quote = '"', escape = '"', strict_mode = true, max_line_size = 20000000,
                      ignore_errors = true, store_rejects = true,
                      rejects_table = 'bad_{table}', rejects_scan = 'scan_{table}')""", [str(path)])


def _check_nothing_vanished(con, path: Path, table: str, header: list[str], gap: int) -> None:
    """An unclosed quote can swallow every line after it. Stop, rather than lose rows in silence."""
    if gap <= 0:
        return
    inside = " + ".join(f"""coalesce(length("{c}") - length(replace("{c}", chr(10), '')), 0)""" for c in header)
    line_breaks = con.execute(f"SELECT coalesce(sum({inside}), 0) FROM raw_{table}").fetchone()[0]
    if gap > line_breaks:
        raise BadFolder(f"{path.name}: about {gap - line_breaks} lines could not be read. Look for an unclosed quote mark")
