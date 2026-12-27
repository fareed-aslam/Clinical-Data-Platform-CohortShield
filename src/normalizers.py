"""Deterministic normalization rules for dates, generic drug names, and lab units.

Every rule is written as a pure function so it is transparent, auditable,
and easy to unit-test or extend live.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Callable, Dict, Optional, Tuple

from src.config import MAX_VALID_DATE, MIN_VALID_DATE

# ---------------------------------------------------------------------------
# 1. Date Normalization (Single Format: YYYY-MM-DD, using calendar date as written)
# ---------------------------------------------------------------------------

_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?$")
_US_DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


def normalize_date(raw: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """Parse raw date/timestamp string into canonical YYYY-MM-DD calendar date.

    Returns (normalized_date_str, error_reason).
    Blank/None returns (None, None) so caller decides if required or optional.
    Uses the calendar date directly as written (no UTC->local timezone shift).
    """
    if raw is None:
        return None, None
    text = raw.strip()
    if not text:
        return None, None

    m = _ISO_DATE_RE.match(text)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m2 = _US_DATE_RE.match(text)
        if m2:
            mo, d, y = int(m2.group(1)), int(m2.group(2)), int(m2.group(3))
        else:
            return None, f"unparseable_date_format: '{text}'"

    try:
        parsed = date(y, mo, d)
    except ValueError:
        return None, f"invalid_calendar_date: '{text}'"

    if parsed < MIN_VALID_DATE or parsed > MAX_VALID_DATE:
        return None, f"impossible_date_out_of_range: '{parsed.isoformat()}'"

    return parsed.isoformat(), None


# ---------------------------------------------------------------------------
# 2. Generic Drug Name Normalization
# ---------------------------------------------------------------------------

# Brand-only or ambiguous product names mapped explicitly to WHO/RxNorm INN generic names
BRAND_TO_GENERIC: Dict[str, str] = {
    "camila": "norethindrone",
    "errin": "norethindrone",
    "jolivette": "norethindrone",
    "kyleena": "levonorgestrel",
    "liletta": "levonorgestrel",
    "mirena": "levonorgestrel",
    "estrostep fe": "ethinyl estradiol / norethindrone",
    "levora": "ethinyl estradiol / levonorgestrel",
    "natazia": "dienogest / estradiol valerate",
    "norinyl": "ethinyl estradiol / norethindrone",
    "nuvaring": "ethinyl estradiol / etonogestrel",
    "ortho tri-cyclen": "ethinyl estradiol / norgestimate",
    "seasonique": "ethinyl estradiol / levonorgestrel",
    "trinessa": "ethinyl estradiol / norgestimate",
    "yaz": "drospirenone / ethinyl estradiol",
    "verzenio": "abemaciclib",
    "pulmozyme": "dornase alfa",
    "humalog": "insulin lispro",
    "humulin": "insulin human",
    "epogen": "epoetin alfa",
    "tegretol": "carbamazepine",
    "enovid": "mestranol / norethynodrel",
    "glucophage": "metformin",
    "fortamet": "metformin",
    "glumetza": "metformin",
}

# Leading packaging/release/volume prefixes to strip
_LEADING_PREFIX_RE = re.compile(
    r"^(?:"
    r"abuse-deterrent\s+|"
    r"nda\d+\s+|"
    r"\d+(?:\.\d+)?\s*(?:hr|ml|actuat|mg|mcg|unt|day)\s+"
    r")+",
    re.IGNORECASE,
)

# Bracketed brand names like [Humulin], [Tegretol]
_BRACKET_BRAND_RE = re.compile(r"\s*\[[^\]]*\]\s*")

# Dosage / strength boundary where ingredient name ends (e.g. "500 MG", "0.09 MG/ACTUAT", "28 Day Pack")
_DOSAGE_START_RE = re.compile(
    r"\s+\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|l|unt|unit|units|%|meq|actuat|hr|day|/\d+).*",
    re.IGNORECASE,
)

# Common pharmaceutical salt/ester/form suffixes stripped to yield base generic name
_SALT_AND_FORM_RE = re.compile(
    r"\b(?:"
    r"hydrochloride|hydrocholoride|hcl|sodium|potassium|calcium|maleate|monohydrate|"
    r"sulfate|sulphate|bitartrate|acetate|propionate|bromide|mesylate|tartrate|"
    r"succinate|phosphate|citrate|fumarate|besylate|disodium|macrocrystals|"
    r"porcine|modified|human|regular|isophane|extended\s+release|delayed\s+release|"
    r"oral\s+tablet|oral\s+capsule|oral\s+solution|oral\s+suspension|chewable\s+tablet|"
    r"injectable\s+solution|injectable\s+suspension|injection|prefilled\s+syringe|"
    r"transdermal\s+patch|transdermal\s+system|topical\s+cream|metered\s+dose\s+inhaler|"
    r"dry\s+powder\s+inhaler|mucosal\s+spray|pen\s+injector|auto-injector|"
    r"drug\s+implant|intrauterine\s+system|vaginal\s+ring|inhalant\s+solution|"
    r"inhalation\s+solution|28\s+day\s+pack|91\s+day\s+pack|21\s+day"
    r")\b",
    re.IGNORECASE,
)

_WHITESPACE_RE = re.compile(r"\s+")


def _clean_single_ingredient(part: str) -> str:
    text = part.strip().lower()
    # Handle parenthetical generic like "Pulmozyme (Dornase Alfa)"
    paren = re.search(r"\(([^)]+)\)", text)
    if paren:
        base_before = text[: paren.start()].strip()
        if base_before in BRAND_TO_GENERIC:
            return BRAND_TO_GENERIC[base_before]
        text = paren.group(1).strip()

    text = _LEADING_PREFIX_RE.sub("", text)
    text = _DOSAGE_START_RE.sub("", text)
    text = _SALT_AND_FORM_RE.sub("", text)
    text = _WHITESPACE_RE.sub(" ", text).strip(" ,-/")

    # Map known brand names to generic INN
    if text in BRAND_TO_GENERIC:
        return BRAND_TO_GENERIC[text]
    for brand, generic in BRAND_TO_GENERIC.items():
        if text == brand or text.startswith(brand + " "):
            return generic

    # Special cleanup for common patterns like "24hr nicotine" or "vitamin b 12"
    text = re.sub(r"^\d+\s*hr\s+", "", text).strip()
    if text == "vitamin b 12":
        return "cyanocobalamin (vitamin b12)"
    return text or "unknown"


def normalize_drug_name(raw_description: Optional[str]) -> str:
    """Extract canonical lowercase generic drug name(s) from an RxNorm description.

    Examples:
      '24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet' -> 'metformin'
      'amLODIPine 2.5 MG Oral Tablet' -> 'amlodipine'
      'Acetaminophen 325 MG / oxyCODONE Hydrochloride 5 MG Oral Tablet' -> 'acetaminophen / oxycodone'
      'Errin 28 Day Pack' -> 'norethindrone'
    """
    if not raw_description or not raw_description.strip():
        return "unknown"

    cleaned = _BRACKET_BRAND_RE.sub(" ", raw_description.strip())
    # Split combination drugs on " / " or "/" (except ratios like "0.15/30" or "MG/ML")
    if " / " in cleaned:
        parts = [p.strip() for p in cleaned.split(" / ") if p.strip()]
    elif re.match(r"^[A-Za-z]+/[A-Za-z]+$", cleaned):
        parts = cleaned.split("/")
    else:
        parts = [cleaned]

    generics = []
    for p in parts:
        g = _clean_single_ingredient(p)
        if g and g not in generics:
            generics.append(g)

    # Collapse insulin human combinations cleanly
    if any(g == "insulin" for g in generics):
        generics = ["insulin human" if g == "insulin" else g for g in generics]
        generics = list(dict.fromkeys(generics))

    return " / ".join(generics) if generics else "unknown"


# ---------------------------------------------------------------------------
# 3. Lab Test Unit Normalization (One Canonical Unit Per LOINC Code)
# ---------------------------------------------------------------------------

# Maps LOINC code -> (canonical_unit, {accepted_raw_unit_lower: converter_fn})
UnitConverter = Callable[[float], float]

LAB_UNIT_SPECS: Dict[str, Tuple[str, Dict[str, UnitConverter]]] = {
    # Hemoglobin A1c: canonical '%'. Supports IFCC mmol/mol -> NGSP % conversion.
    "4548-4": (
        "%",
        {
            "%": lambda v: v,
            "percent": lambda v: v,
            "mmol/mol": lambda v: round(0.09148 * v + 2.152, 2),
        },
    ),
    # Liver enzymes: [iU]/L is equivalent to U/L
    "1742-6": ("U/L", {"u/l": lambda v: v, "[iu]/l": lambda v: v, "iu/l": lambda v: v}),
    "1920-8": ("U/L", {"u/l": lambda v: v, "[iu]/l": lambda v: v, "iu/l": lambda v: v}),
    "6768-6": ("U/L", {"u/l": lambda v: v, "[iu]/l": lambda v: v, "iu/l": lambda v: v}),
    # eGFR: standardize mL/min label to canonical UCUM mL/min/{1.73_m2}
    "33914-3": (
        "mL/min/{1.73_m2}",
        {
            "ml/min/{1.73_m2}": lambda v: v,
            "ml/min/1.73m2": lambda v: v,
            "ml/min": lambda v: v,
        },
    ),
    # Globulin: canonical g/L (1 g/dL = 10 g/L). Note: Synthea source data quirk documented in report.
    "10834-0": (
        "g/L",
        {
            "g/l": lambda v: v,
            "g/dl": lambda v: round(v * 10.0, 2),
        },
    ),
    # Blood Glucose: canonical mg/dL (1 mmol/L = 18.0182 mg/dL)
    "2339-0": (
        "mg/dL",
        {
            "mg/dl": lambda v: v,
            "mmol/l": lambda v: round(v * 18.0182, 2),
        },
    ),
    # Body Weight: canonical kg
    "29463-7": (
        "kg",
        {
            "kg": lambda v: v,
            "lb": lambda v: round(v * 0.453592, 2),
            "[lb_av]": lambda v: round(v * 0.453592, 2),
        },
    ),
    # Body Height: canonical cm
    "8302-2": (
        "cm",
        {
            "cm": lambda v: v,
            "m": lambda v: round(v * 100.0, 2),
            "in": lambda v: round(v * 2.54, 2),
            "[in_i]": lambda v: round(v * 2.54, 2),
        },
    ),
    # Body Temperature: canonical Cel
    "8310-5": (
        "Cel",
        {
            "cel": lambda v: v,
            "c": lambda v: v,
            "[degf]": lambda v: round((v - 32.0) * 5.0 / 9.0, 2),
            "f": lambda v: round((v - 32.0) * 5.0 / 9.0, 2),
        },
    ),
}

# Plausible clinical value ranges for critical labs to catch unit-mismatch or corrupt values
PLAUSIBLE_LAB_RANGES: Dict[str, Tuple[float, float]] = {
    "4548-4": (1.0, 25.0),  # HbA1c %
}


def normalize_lab_observation(
    code: str,
    raw_value: Optional[str],
    raw_unit: Optional[str],
    obs_type: Optional[str],
) -> Tuple[Optional[float], Optional[str], bool, Optional[str]]:
    """Normalize a numeric observation's value and unit.

    Returns (numeric_value, canonical_unit, was_converted, error_reason).
    For non-numeric ('text') observations, returns (None, cleaned_unit, False, None).
    """
    obs_type_clean = (obs_type or "").strip().lower()
    unit_clean = (raw_unit or "").strip()

    if obs_type_clean != "numeric":
        return None, (unit_clean if unit_clean else None), False, None

    if raw_value is None or not str(raw_value).strip():
        return None, None, False, "missing_numeric_value"

    try:
        val = float(str(raw_value).strip())
    except ValueError:
        return None, None, False, f"non_numeric_value_for_numeric_type: '{raw_value}'"

    if code in LAB_UNIT_SPECS:
        canonical_unit, converters = LAB_UNIT_SPECS[code]
        unit_key = unit_clean.lower()
        if unit_key not in converters:
            return (
                None,
                None,
                False,
                f"incompatible_lab_unit: code={code} got='{unit_clean}' expected_canonical='{canonical_unit}'",
            )
        converted_val = converters[unit_key](val)
        was_converted = unit_clean != canonical_unit
        if code in PLAUSIBLE_LAB_RANGES:
            lo, hi = PLAUSIBLE_LAB_RANGES[code]
            if not (lo <= converted_val <= hi):
                return (
                    None,
                    None,
                    False,
                    f"implausible_lab_value: code={code} value={converted_val} {canonical_unit} outside [{lo}, {hi}]",
                )
        return converted_val, canonical_unit, was_converted, None

    # For other LOINC codes not in explicit multi-unit table, preserve valid numeric value & unit
    if not unit_clean:
        return None, None, False, f"missing_unit_for_numeric_lab: code={code}"

    return val, unit_clean, False, None
