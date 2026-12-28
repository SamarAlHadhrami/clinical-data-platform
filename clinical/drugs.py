"""Turn a product label into generic drug names.

'24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet' -> 'metformin'
"""
import re

from .rules import CONFIG

BRANDS = CONFIG["brand_to_generic"]
PREFIX = re.compile(r"^(nda\d+|abuse-deterrent|[\d.]+\s*(hr|ml|actuat))\s+")
DOSE = re.compile(r"\s+[\d.,]+\s*(mg|mcg|ug|g|unt|meq|ml|%)(\b|/|$).*")
FORM = re.compile(r"\s+(oral|injection|injectable|topical|tablet|capsule|chewable)\b.*")
# Words that describe the salt or source, not the drug. Kept when they come first ("sodium chloride").
EXTRA = {"hydrochloride", "hydrocholoride", "hydrobromide", "bitartrate", "maleate", "succinate",
         "propionate", "acetate", "monohydrate", "bromide", "potassium", "sodium", "sulfate",
         "porcine", "modified", "human", "macrocrystals", "isophane", "regular"}


def _ingredient(text: str) -> str:
    text = FORM.sub("", DOSE.sub("", text.strip()))
    words = text.split()
    if words and words[0] == "regular":
        words = words[1:]
    if words and words[0] == "ferrous":
        return " ".join(words)
    return " ".join(words[:1] + [w for w in words[1:] if w not in EXTRA])


def generic_name(label: str) -> str:
    """Generic name in lower case. Combination drugs are joined with ' + ' in A-Z order."""
    text = " ".join(label.lower().split())
    for brand, generic in BRANDS.items():
        if re.search(rf"\b{re.escape(brand)}\b", text):
            return generic
    text = re.sub(r"\[.*?\]|\(.*?\)", "", text).strip()
    while PREFIX.match(text):
        text = PREFIX.sub("", text)
    has_dose = any(ch.isdigit() for ch in text)
    parts = re.split(r"\s+/\s+" if has_dose else r"\s*/\s*", text)
    names = sorted({name for name in map(_ingredient, parts) if name})
    return " + ".join(names) or text
