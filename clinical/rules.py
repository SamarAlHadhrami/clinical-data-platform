"""Every rule the pipeline applies: what it does to a row, and why."""
import json
from pathlib import Path

CONFIG = json.loads((Path(__file__).parent / "config" / "rules.json").read_text(encoding="utf-8"))

# rule -> (action, why). "removed" rows are also listed one by one in removed_rows.csv.
RULES = {
    "MALFORMED_LINE": ("removed", "The CSV line has the wrong number of columns or broken quotes"),
    "EXACT_DUPLICATE": ("removed", "Every column is the same as an earlier row"),
    "REPEATED_RESULT": ("removed", "Same patient, time, test and value as an earlier row"),
    "MISSING_PATIENT": ("removed", "The patient ID is blank"),
    "DUPLICATE_PATIENT_ID": ("removed", "This patient ID already belongs to an earlier, different row"),
    "BAD_BIRTH_DATE": ("removed", "Birth date is blank, impossible, in the future or before 1900"),
    "UNKNOWN_PATIENT": ("removed", "The patient ID is not in patients.csv"),
    "PATIENT_WAS_REMOVED": ("removed", "The patient's own row was removed, so this record has no valid owner"),
    "MISSING_CODE": ("removed", "The diagnosis or test code is blank"),
    "MISSING_DRUG": ("removed", "No drug name, and the code does not tell us the name"),
    "MISSING_DATE": ("removed", "The date is blank"),
    "INVALID_DATE": ("removed", "Not a real calendar date, or not in YYYY-MM-DD order"),
    "FUTURE_DATE": ("removed", "The date is after the day the pipeline ran"),
    "BEFORE_BIRTH": ("removed", "The date is before the patient was born"),
    "MISSING_VALUE": ("removed", "The test has no result"),
    "BAD_NUMBER": ("removed", "A number was expected, but the value is not a number"),
    "MISSING_UNIT": ("removed", "A numeric result with no unit cannot be read safely"),
    "UNKNOWN_UNIT": ("removed", "We have no safe way to convert this unit for this test"),
    "IMPLAUSIBLE_VALUE": ("removed", "The number is not possible in a human for this unit"),
    "DATE_FORMAT": ("changed", "Timestamp cut to its calendar date, exactly as written"),
    "GENERIC_NAME": ("changed", "Product label replaced by the generic drug name"),
    "UNIT_SPELLING": ("changed", "Same unit written another way, such as [iU]/L and U/L"),
    "UNIT_CONVERTED": ("changed", "Value converted to the one unit used for this test"),
    "UNIT_LABEL_FIXED": ("changed", "The label does not fit this test (globulin in g/L, eGFR in mL/min). Number kept, label corrected"),
    "UNIT_LABEL_SWAPPED": ("changed", "The number is only possible in another unit (total protein of 68 marked g/dL is 68 g/L). Converted to the unit used for this test"),
    "PAYLOAD_REMOVED": ("changed", "Raw heart trace or image removed: not a lab value, and could identify a person"),
    "BAD_STOP_DATE": ("changed", "Stop date is impossible or before the start, so it was blanked"),
    "BAD_DEATH_DATE": ("changed", "Death date is impossible or before birth, so it was blanked"),
    "NO_STOP_DATE": ("flagged", "Blank stop date kept as blank: it means still active"),
    "NO_ENCOUNTER": ("flagged", "Blank visit ID kept as blank: the result is still valid"),
    "AFTER_DEATH": ("flagged", "Dated after death. Kept, because death certificates and late results are normal"),
    "CONFLICTING_RESULT": ("flagged", "Same patient, time and test but different numbers. All kept, we cannot pick one"),
    "EXTREME_VALUE": ("flagged", "Far above the usual range, but not provably wrong. Kept, so a person can review it"),
    "SAME_DRUG_SAME_START": ("flagged", "Same drug and start time on more than one row, but other columns differ. Kept"),
    "SHARED_SSN": ("flagged", "Two patients share one SSN but are different people. Patient ID is used instead"),
}
