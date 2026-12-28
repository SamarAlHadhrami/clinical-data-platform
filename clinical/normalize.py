"""Cleaning rules. Each table goes: label every row with the first rule it breaks, log it, keep the rest."""
from datetime import date

from .drugs import generic_name
from .rules import CONFIG

DATE_PATTERN = r"\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?"
TEXT_LIMIT = 200  # longer text values are heart traces or images, not lab results


def prepare(con, today: date) -> None:
    """Small SQL helpers and the lookup tables from rules.json."""
    con.execute("CREATE TABLE noted (tbl VARCHAR, rule VARCHAR, n BIGINT)")
    con.execute("CREATE MACRO blank(x) AS nullif(trim(x), '')")
    con.execute("CREATE MACRO blank_word(x) AS CASE WHEN lower(trim(x)) IN ('', 'null', 'n/a', 'nan') THEN NULL ELSE trim(x) END")
    # The calendar date exactly as written: first 10 characters, no time zone maths.
    con.execute(f"""CREATE MACRO calendar(x) AS CASE WHEN regexp_full_match(trim(x), '{DATE_PATTERN}')
                    THEN try_cast(left(trim(x), 10) AS DATE) END""")
    con.execute("""CREATE MACRO age_on(birth, d) AS date_diff('year', birth, d)
                   - CASE WHEN (month(d), day(d)) < (month(birth), day(birth)) THEN 1 ELSE 0 END""")
    con.execute(f"CREATE MACRO run_day() AS DATE '{today.isoformat()}'")

    con.execute("CREATE TABLE unit_alias (alias VARCHAR, unit VARCHAR)")
    con.executemany("INSERT INTO unit_alias VALUES (?, ?)", list(CONFIG["unit_aliases"].items()))
    con.execute("""CREATE TABLE lab_rule (code VARCHAR, name VARCHAR, unit VARCHAR, lo DOUBLE, hi DOUBLE, wrong_labels VARCHAR[],
                   true_unit VARCHAR, review_above DOUBLE)""")
    con.execute("""CREATE TABLE lab_convert (code VARCHAR, from_unit VARCHAR, factor DOUBLE, plus DOUBLE,
                   in_lo DOUBLE, in_hi DOUBLE)""")
    for code, lab in CONFIG["labs"].items():
        con.execute("INSERT INTO lab_rule VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [code, lab["name"], lab["unit"], *lab["range"], lab.get("mislabelled_as", []),
                     lab.get("right_label_wrong_scale"), lab.get("review_above")])
        for unit, c in lab.get("convert", {}).items():
            con.execute("INSERT INTO lab_convert VALUES (?, ?, ?, ?, ?, ?)",
                        [code, unit, c["factor"], c["offset"], *c["input_range"]])


def _split(con, table: str) -> None:
    """Move rows that broke a rule from labelled_<table> to the log. The rest become kept_<table>."""
    con.execute(f"INSERT INTO removed SELECT '{table}', source_row, rule FROM labelled_{table} WHERE rule IS NOT NULL")
    con.execute(f"CREATE TABLE kept_{table} AS SELECT * EXCLUDE (rule) FROM labelled_{table} WHERE rule IS NULL")
    con.execute(f"DROP TABLE labelled_{table}")


def _note(con, table: str, rule: str, where: str) -> None:
    """Count kept rows that were changed or flagged."""
    con.execute(f"INSERT INTO noted SELECT '{table}', '{rule}', count(*) FROM kept_{table} WHERE {where}")


def _is_repeat(con, table: str) -> str:
    """SQL that is true when the whole raw row was already seen."""
    columns = [f'"{r[0]}"' for r in con.execute(f"DESCRIBE raw_{table}").fetchall() if r[0] != "source_row"]
    return f"row_number() OVER (PARTITION BY {', '.join(columns)} ORDER BY source_row) > 1"


def _owner_rules(d: str, raw_date: str) -> str:
    """Checks shared by all three event tables: a known patient and a possible date.

    Every kept patient has a birth date, so a blank `birth` means the join found no patient.
    """
    return f"""
        WHEN r.pid IS NULL THEN 'MISSING_PATIENT'
        WHEN birth IS NULL AND r.pid IN (SELECT lower(trim(Id)) FROM raw_patients) THEN 'PATIENT_WAS_REMOVED'
        WHEN birth IS NULL THEN 'UNKNOWN_PATIENT'
        WHEN {raw_date} IS NULL THEN 'MISSING_DATE'
        WHEN {d} IS NULL THEN 'INVALID_DATE'
        WHEN {d} > run_day() THEN 'FUTURE_DATE'
        WHEN {d} < birth THEN 'BEFORE_BIRTH'"""


def clean_patients(con) -> None:
    con.execute(f"""
        CREATE TABLE labelled_patients AS
        WITH r AS (
            SELECT *, {_is_repeat(con, 'patients')} AS repeated, lower(blank(Id)) AS pid,
                   calendar(BIRTHDATE) AS birth, calendar(DEATHDATE) AS death
            FROM raw_patients
        ), checked AS (
            SELECT *, CASE WHEN repeated THEN 'EXACT_DUPLICATE'
                           WHEN pid IS NULL THEN 'MISSING_PATIENT'
                           WHEN birth IS NULL OR birth > run_day() OR birth < DATE '1900-01-01' THEN 'BAD_BIRTH_DATE'
                      END AS first_rule
            FROM r
        )
        SELECT source_row, pid, birth, CASE WHEN death BETWEEN birth AND run_day() THEN death END AS death,
               blank(DEATHDATE) AS raw_death, blank(SSN) AS ssn, blank(DRIVERS) AS drivers, blank(PASSPORT) AS passport,
               blank(concat_ws(' ', blank(FIRST), blank(LAST))) AS full_name, blank(ADDRESS) AS address,
               upper(blank(GENDER)) AS sex, lower(blank(RACE)) AS race, lower(blank(ETHNICITY)) AS ethnicity,
               coalesce(first_rule, CASE WHEN row_number() OVER (PARTITION BY pid, first_rule ORDER BY source_row) > 1
                                         THEN 'DUPLICATE_PATIENT_ID' END) AS rule
        FROM checked""")
    _split(con, "patients")
    _note(con, "patients", "BAD_DEATH_DATE", "raw_death IS NOT NULL AND death IS NULL")
    _note(con, "patients", "SHARED_SSN", "ssn IN (SELECT ssn FROM kept_patients GROUP BY ssn HAVING count(*) > 1)")


def clean_conditions(con) -> None:
    con.execute(f"""
        CREATE TABLE labelled_conditions AS
        WITH r AS (
            SELECT source_row, lower(blank(PATIENT)) AS pid, blank(ENCOUNTER) AS encounter, blank_word(CODE) AS code,
                   blank_word(DESCRIPTION) AS description, blank_word(START) AS raw_start, blank_word(STOP) AS raw_stop,
                   calendar(START) AS start_date, calendar(STOP) AS stop_date,
                   {_is_repeat(con, 'conditions')} AS repeated
            FROM raw_conditions
        )
        SELECT r.*, p.birth, p.death, CASE WHEN repeated THEN 'EXACT_DUPLICATE'
            {_owner_rules('start_date', 'raw_start')}
            WHEN code IS NULL THEN 'MISSING_CODE' END AS rule
        FROM r LEFT JOIN kept_patients p USING (pid)""")
    _split(con, "conditions")
    _fix_stop_dates(con, "conditions")


def clean_medications(con) -> None:
    labels = [r[0] for r in con.execute(
        "SELECT DISTINCT blank_word(DESCRIPTION) FROM raw_medications WHERE blank_word(DESCRIPTION) IS NOT NULL").fetchall()]
    con.execute("CREATE TABLE drug_name (label VARCHAR, generic VARCHAR)")
    if labels:
        con.executemany("INSERT INTO drug_name VALUES (?, ?)", [(label, generic_name(label)) for label in labels])
    con.execute(f"""
        CREATE TABLE labelled_medications AS
        WITH code_label AS (  -- lets a blank name be filled from the same code on other rows
            SELECT blank_word(CODE) AS known_code, mode(blank_word(DESCRIPTION)) AS known_label FROM raw_medications
            WHERE blank_word(CODE) IS NOT NULL GROUP BY 1
        ), r AS (
            SELECT source_row, lower(blank(PATIENT)) AS pid, blank(ENCOUNTER) AS encounter, blank_word(CODE) AS code,
                   coalesce(blank_word(DESCRIPTION), known_label) AS label,
                   blank_word(START) AS raw_start, blank_word(STOP) AS raw_stop,
                   calendar(START) AS start_date, calendar(STOP) AS stop_date,
                   {_is_repeat(con, 'medications')} AS repeated
            FROM raw_medications LEFT JOIN code_label ON known_code = blank_word(CODE)
        )
        SELECT r.*, d.generic AS drug, p.birth, p.death, CASE WHEN repeated THEN 'EXACT_DUPLICATE'
            {_owner_rules('start_date', 'raw_start')}
            WHEN d.generic IS NULL THEN 'MISSING_DRUG' END AS rule
        FROM r LEFT JOIN kept_patients p USING (pid) LEFT JOIN drug_name d ON d.label = r.label""")
    _split(con, "medications")
    _note(con, "medications", "GENERIC_NAME", "drug <> label")
    _fix_stop_dates(con, "medications")
    con.execute("""INSERT INTO noted SELECT 'medications', 'SAME_DRUG_SAME_START', coalesce(sum(n), 0) FROM
                   (SELECT count(*) AS n FROM kept_medications GROUP BY pid, drug, raw_start HAVING count(*) > 1)""")


def _fix_stop_dates(con, table: str) -> None:
    bad = "raw_stop IS NOT NULL AND (stop_date IS NULL OR stop_date < start_date OR raw_stop < raw_start)"
    _note(con, table, "BAD_STOP_DATE", bad)
    _note(con, table, "NO_STOP_DATE", "raw_stop IS NULL")
    _note(con, table, "NO_ENCOUNTER", "encounter IS NULL")
    _note(con, table, "DATE_FORMAT", "length(raw_start) > 10")
    _note(con, table, "AFTER_DEATH", "start_date > death")
    con.execute(f"UPDATE kept_{table} SET stop_date = NULL WHERE {bad}")


def clean_observations(con) -> None:
    con.execute(f"""
        CREATE TABLE typed_observations AS
        SELECT source_row, lower(blank(PATIENT)) AS pid, blank(ENCOUNTER) AS encounter, blank_word(o.CODE) AS code,
               blank_word(DESCRIPTION) AS description, blank_word(DATE) AS raw_date, calendar(DATE) AS obs_date,
               blank_word(VALUE) AS raw_value, blank_word(UNITS) AS raw_unit,
               coalesce(a.unit, blank_word(UNITS)) AS unit,
               try_cast(blank_word(VALUE) AS DOUBLE) AS number,
               -- Tests in rules.json are always numeric, whatever the TYPE column says.
               l.code IS NOT NULL OR lower(trim(TYPE)) = 'numeric' AS is_numeric,
               repeated
        FROM (SELECT *, {_is_repeat(con, 'observations')} AS repeated FROM raw_observations) o
        LEFT JOIN unit_alias a ON a.alias = trim(UNITS)
        LEFT JOIN lab_rule l ON l.code = trim(o.CODE)""")
    # One unit per test: from rules.json, or else the unit most rows of that test use.
    con.execute("""
        CREATE TABLE lab_unit AS
        SELECT code, coalesce(any_value(l.unit), mode(t.unit)) AS standard, any_value(lo) AS lo, any_value(hi) AS hi,
               any_value(wrong_labels) AS wrong_labels, any_value(true_unit) AS true_unit,
               any_value(review_above) AS review_above
        FROM typed_observations t LEFT JOIN lab_rule l USING (code) WHERE is_numeric GROUP BY code""")
    con.execute(f"""
        CREATE TABLE labelled_observations AS
        WITH converted AS (
            SELECT t.*, u.standard, u.lo, u.hi, u.review_above, u.true_unit AS unit_true, p.birth, p.death,
                CASE WHEN NOT is_numeric THEN 'TEXT'
                     -- The label is the expected one, but the number only fits the other unit named in rules.json.
                     WHEN t.unit = u.standard AND u.true_unit IS NOT NULL AND number NOT BETWEEN u.lo AND u.hi
                          AND number BETWEEN c.in_lo AND c.in_hi THEN 'UNIT_LABEL_SWAPPED'
                     WHEN t.unit = u.standard THEN 'AS_IS'
                     WHEN number BETWEEN c.in_lo AND c.in_hi THEN 'UNIT_CONVERTED'
                     WHEN list_contains(u.wrong_labels, t.unit) AND number BETWEEN u.lo AND u.hi THEN 'UNIT_LABEL_FIXED'
                     WHEN c.from_unit IS NOT NULL OR list_contains(u.wrong_labels, t.unit) THEN 'IMPLAUSIBLE_VALUE'
                     ELSE 'UNKNOWN_UNIT' END AS unit_step,
                CASE WHEN unit_step IN ('UNIT_CONVERTED', 'UNIT_LABEL_SWAPPED') THEN round(number * c.factor + c.plus, 2) ELSE number END AS value_num
            FROM typed_observations t
            LEFT JOIN kept_patients p USING (pid)
            LEFT JOIN lab_unit u ON u.code = t.code
            LEFT JOIN lab_convert c ON c.code = t.code
                AND c.from_unit = CASE WHEN t.unit = u.standard THEN u.true_unit ELSE t.unit END
        ), checked AS (
            SELECT r.*, CASE WHEN repeated THEN 'EXACT_DUPLICATE'
                {_owner_rules('obs_date', 'raw_date')}
                WHEN code IS NULL THEN 'MISSING_CODE'
                WHEN raw_value IS NULL THEN 'MISSING_VALUE'
                WHEN is_numeric AND (number IS NULL OR NOT isfinite(number)) THEN 'BAD_NUMBER'
                WHEN is_numeric AND unit IS NULL THEN 'MISSING_UNIT'
                WHEN unit_step IN ('UNKNOWN_UNIT', 'IMPLAUSIBLE_VALUE') THEN unit_step
                WHEN is_numeric AND value_num NOT BETWEEN lo AND hi THEN 'IMPLAUSIBLE_VALUE' END AS first_rule
            FROM converted r
        )
        SELECT * EXCLUDE (first_rule), coalesce(first_rule, CASE WHEN row_number() OVER (
                PARTITION BY first_rule, pid, raw_date, code, is_numeric, value_num, CASE WHEN is_numeric THEN NULL ELSE raw_value END
                ORDER BY encounter NULLS LAST, source_row) > 1 THEN 'REPEATED_RESULT' END) AS rule
        FROM checked""")
    con.execute("DROP TABLE typed_observations")
    _split(con, "observations")
    _note(con, "observations", "DATE_FORMAT", "length(raw_date) > 10")
    _note(con, "observations", "UNIT_SPELLING", "is_numeric AND raw_unit <> unit")
    _note(con, "observations", "UNIT_CONVERTED", "unit_step = 'UNIT_CONVERTED'")
    _note(con, "observations", "UNIT_LABEL_FIXED", "unit_step = 'UNIT_LABEL_FIXED'")
    _note(con, "observations", "UNIT_LABEL_SWAPPED", "unit_step = 'UNIT_LABEL_SWAPPED'")
    _note(con, "observations", "EXTREME_VALUE", "value_num > review_above")
    _note(con, "observations", "PAYLOAD_REMOVED", f"NOT is_numeric AND length(raw_value) > {TEXT_LIMIT}")
    _note(con, "observations", "NO_ENCOUNTER", "encounter IS NULL")
    _note(con, "observations", "AFTER_DEATH", "obs_date > death")
    con.execute("""INSERT INTO noted SELECT 'observations', 'CONFLICTING_RESULT', coalesce(sum(n), 0) FROM
                   (SELECT count(*) AS n FROM kept_observations WHERE is_numeric GROUP BY pid, raw_date, code HAVING count(*) > 1)""")


def clean_all(con, today: date) -> None:
    prepare(con, today)
    clean_patients(con)  # first, because the others check their owner against it
    clean_conditions(con)
    clean_medications(con)
    clean_observations(con)
