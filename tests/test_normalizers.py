"""Unit tests for deterministic date, generic drug, and lab unit normalizers."""

import pytest

from src.normalizers import normalize_date, normalize_drug_name, normalize_lab_observation


class TestDateNormalization:
    def test_iso_date_and_utc_timestamp_use_calendar_date(self):
        assert normalize_date("1957-04-07") == ("1957-04-07", None)
        assert normalize_date("2012-05-06T23:59:59Z") == ("2012-05-06", None)
        assert normalize_date("05/06/2012") == ("2012-05-06", None)

    def test_blank_returns_none_without_error(self):
        assert normalize_date("") == (None, None)
        assert normalize_date("   ") == (None, None)
        assert normalize_date(None) == (None, None)

    def test_impossible_and_invalid_dates_flagged(self):
        val, err = normalize_date("2021-02-30")
        assert val is None and err is not None and "invalid_calendar_date" in err

        val, err = normalize_date("2099-01-01")
        assert val is None and err is not None and "impossible_date_out_of_range" in err

        val, err = normalize_date("1850-06-15")
        assert val is None and err is not None and "impossible_date_out_of_range" in err

        val, err = normalize_date("not-a-date")
        assert val is None and err is not None and "unparseable_date_format" in err


class TestDrugNormalization:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet", "metformin"),
            ("amLODIPine 2.5 MG Oral Tablet", "amlodipine"),
            ("lisinopril 10 MG Oral Tablet", "lisinopril"),
            ("1 ML Epoetin Alfa 4000 UNT/ML Injection [Epogen]", "epoetin alfa"),
            ("Errin 28 Day Pack", "norethindrone"),
            ("Kyleena 19.5 MG Intrauterine System", "levonorgestrel"),
            ("Acetaminophen 325 MG / oxyCODONE Hydrochloride 5 MG Oral Tablet", "acetaminophen / oxycodone"),
            ("NDA020503 200 ACTUAT Albuterol 0.09 MG/ACTUAT Metered Dose Inhaler", "albuterol"),
            ("Pulmozyme (Dornase Alfa)", "dornase alfa"),
            ("Carbamazepine[Tegretol]", "carbamazepine"),
        ],
    )
    def test_generic_drug_mapping(self, raw, expected):
        assert normalize_drug_name(raw) == expected


class TestLabUnitNormalization:
    def test_hba1c_percent_and_ifcc_conversion(self):
        val, unit, conv, err = normalize_lab_observation("4548-4", "6.2", "%", "numeric")
        assert (val, unit, conv, err) == (6.2, "%", False, None)

        # IFCC 50 mmol/mol -> 0.09148 * 50 + 2.152 = 6.73%
        val, unit, conv, err = normalize_lab_observation("4548-4", "50", "mmol/mol", "numeric")
        assert err is None and unit == "%" and conv is True and abs(val - 6.73) < 0.02

    def test_hba1c_wrong_unit_rejected(self):
        val, unit, conv, err = normalize_lab_observation("4548-4", "140", "mg/dL", "numeric")
        assert val is None and err is not None and "incompatible_lab_unit" in err

    def test_liver_enzyme_unit_equivalence(self):
        val, unit, conv, err = normalize_lab_observation("1742-6", "150.5", "[iU]/L", "numeric")
        assert (val, unit, conv, err) == (150.5, "U/L", True, None)

    def test_text_observation_allows_blank_unit(self):
        val, unit, conv, err = normalize_lab_observation("72166-2", "Never smoker", "", "text")
        assert (val, unit, conv, err) == (None, None, False, None)
