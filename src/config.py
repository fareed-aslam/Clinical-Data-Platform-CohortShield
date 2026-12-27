"""Central configuration and clinical coding constants."""

from datetime import date

# Clinical reference codes
TYPE2_DIABETES_SNOMED = "44054006"
HBA1C_LOINC = "4548-4"
METFORMIN_GENERIC = "metformin"

# Privacy thresholds
K_ANONYMITY_THRESHOLD = 10
MAX_SESSION_QUERIES = 50
DATE_SHIFT_MAX_DAYS = 180

# Plausible calendar date boundaries for clinical records
MIN_VALID_DATE = date(1900, 1, 1)
MAX_VALID_DATE = date(2026, 12, 31)

# Required CSV files in a valid data directory
REQUIRED_CSV_FILES = (
    "patients.csv",
    "conditions.csv",
    "medications.csv",
    "observations.csv",
)

# Direct & quasi-identifying PII columns stripped from patients table
PATIENT_PII_COLUMNS = (
    "SSN",
    "DRIVERS",
    "PASSPORT",
    "PREFIX",
    "FIRST",
    "LAST",
    "SUFFIX",
    "MAIDEN",
    "BIRTHPLACE",
    "ADDRESS",
    "CITY",
    "COUNTY",
    "ZIP",
    "LAT",
    "LON",
)
