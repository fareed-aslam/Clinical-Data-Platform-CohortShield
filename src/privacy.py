"""Privacy & De-identification primitives:
- Stable HMAC-SHA256 pseudonymization for Patient, Encounter, and Payer IDs
- Deterministic per-patient Date Shifting (HIPAA Safe Harbor bonus feature)
- Output PII leakage scanner
"""

from __future__ import annotations

import hashlib
import hmac
import re
from datetime import date, timedelta
from typing import Optional

from src.config import DATE_SHIFT_MAX_DAYS

# Regexes to verify zero identifying details leak into any clean table or API response
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")


class PrivacyEngine:
    """Stateless, deterministic pseudonymization and date-shifting engine."""

    def __init__(self, salt: str, enable_date_shifting: bool = False) -> None:
        if not salt or len(salt) < 8:
            raise ValueError("Privacy salt must be at least 8 characters.")
        self._salt_bytes = salt.encode("utf-8")
        self.enable_date_shifting = enable_date_shifting

    def _hmac_hex(self, namespace: str, raw_value: str) -> str:
        msg = f"{namespace}:{raw_value}".encode("utf-8")
        return hmac.new(self._salt_bytes, msg, hashlib.sha256).hexdigest()

    def pseudonymize_id(self, prefix: str, raw_id: Optional[str]) -> Optional[str]:
        """Generate a stable, irreversible pseudonymous ID (e.g. PAT_a1b2c3d4e5f6)."""
        if raw_id is None or not str(raw_id).strip():
            return None
        digest = self._hmac_hex(prefix, str(raw_id).strip())[:12]
        return f"{prefix}_{digest}"

    def patient_date_offset_days(self, raw_patient_id: str) -> int:
        """Compute a deterministic non-zero date shift in [-180, +180] days for a patient.

        Because the exact same offset is applied to BIRTHDATE, DEATHDATE, conditions,
        medications, and observations for that patient:
          - Age at any clinical event is 100% preserved
          - Relative ordering and day intervals between events are 100% preserved
          - Original calendar dates are obscured
        """
        if not self.enable_date_shifting:
            return 0
        digest = self._hmac_hex("DATE_SHIFT", raw_patient_id.strip())
        num = int(digest[:8], 16)
        # Map to [-DATE_SHIFT_MAX_DAYS, +DATE_SHIFT_MAX_DAYS] excluding 0
        span = DATE_SHIFT_MAX_DAYS * 2
        offset = (num % span) - DATE_SHIFT_MAX_DAYS
        if offset >= 0:
            offset += 1
        return offset

    def shift_iso_date(self, iso_date: Optional[str], offset_days: int) -> Optional[str]:
        """Shift a canonical YYYY-MM-DD date string by offset_days."""
        if iso_date is None or offset_days == 0:
            return iso_date
        d = date.fromisoformat(iso_date)
        return (d + timedelta(days=offset_days)).isoformat()


def scan_text_for_pii_leaks(text: str, sample_names: Optional[list[str]] = None) -> list[str]:
    """Check serialized output text for accidental SSNs, raw UUIDs, or patient names."""
    findings: list[str] = []
    if _SSN_RE.search(text):
        findings.append("SSN pattern detected in output")
    if _UUID_RE.search(text):
        findings.append("Raw UUID identifier detected in output")
    if sample_names:
        lower = text.lower()
        for name in sample_names:
            if name and len(name) >= 4 and name.lower() in lower:
                findings.append(f"Patient name token detected in output: '{name}'")
                break
    return findings
