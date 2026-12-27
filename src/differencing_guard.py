"""Live Differencing-Attack Firewall (Bonus Privacy Feature).

Why this exists:
  Simple k-anonymity (refusing counts < 10) stops single-query re-identification,
  but fails against multi-query differencing attacks:
    Q1: "Patients with Diabetes"              -> 382  (allowed, >= 10)
    Q2: "Patients with Diabetes, born != 1957" -> 379  (allowed, >= 10)
    Attacker subtracts Q1 - Q2 = 3 patients!

How this guard stops it:
  For each researcher session, we retain internal (never-exposed) cohort sets
  of previously answered queries. Before releasing a new count, we verify:
    1. Per-session query budget is not exceeded.
    2. Direct k-anonymity: |S_new| >= K (10).
    3. Differencing check: for every prior approved cohort S_prev in the session,
       if S_new != S_prev and symmetric difference |S_new Δ S_prev| < K (10),
       subtracting the two counts would isolate fewer than K individuals -> BLOCKED.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from src.config import K_ANONYMITY_THRESHOLD, MAX_SESSION_QUERIES


@dataclass
class GuardDecision:
    allowed: bool
    decision_code: str  # ALLOWED | BLOCKED_K_ANONYMITY | BLOCKED_DIFFERENCING | BLOCKED_BUDGET
    returned_count: Optional[int]
    reason: str
    session_queries_used: int
    session_budget_limit: int


@dataclass
class _SessionState:
    approved_cohorts: List[Tuple[str, FrozenSet[str]]] = field(default_factory=list)
    query_attempts: int = 0


class DifferencingGuard:
    """Thread-safe stateful privacy firewall enforcing k-anonymity and differencing resistance."""

    def __init__(
        self,
        k_threshold: int = K_ANONYMITY_THRESHOLD,
        max_queries_per_session: int = MAX_SESSION_QUERIES,
    ) -> None:
        self.k_threshold = k_threshold
        self.max_queries_per_session = max_queries_per_session
        self._sessions: Dict[str, _SessionState] = {}
        self._audit_log: List[Dict[str, Any]] = []
        self._lock = Lock()

    def evaluate(
        self,
        session_id: str,
        query_label: str,
        filters: Dict[str, Any],
        matched_patient_ids: FrozenSet[str],
    ) -> GuardDecision:
        """Evaluate whether releasing len(matched_patient_ids) is privacy-safe."""
        with self._lock:
            state = self._sessions.setdefault(session_id, _SessionState())
            state.query_attempts += 1
            count = len(matched_patient_ids)

            if state.query_attempts > self.max_queries_per_session:
                decision = GuardDecision(
                    allowed=False,
                    decision_code="BLOCKED_BUDGET",
                    returned_count=None,
                    reason=(
                        f"Session privacy budget exhausted ({self.max_queries_per_session} queries max) "
                        "to prevent iterative database reconstruction."
                    ),
                    session_queries_used=state.query_attempts,
                    session_budget_limit=self.max_queries_per_session,
                )
                self._record_audit(session_id, query_label, filters, decision)
                return decision

            # Rule 1: Direct k-anonymity suppression (never reveal exact count < K)
            if count < self.k_threshold:
                decision = GuardDecision(
                    allowed=False,
                    decision_code="BLOCKED_K_ANONYMITY",
                    returned_count=None,
                    reason=(
                        f"Count refused: result is below k-anonymity minimum threshold of "
                        f"{self.k_threshold} patients to prevent individual re-identification."
                    ),
                    session_queries_used=state.query_attempts,
                    session_budget_limit=self.max_queries_per_session,
                )
                self._record_audit(session_id, query_label, filters, decision)
                return decision

            # Rule 2: Multi-query differencing / cohort-overlap check
            is_exact_repeat = False
            for prev_label, prev_set in state.approved_cohorts:
                if matched_patient_ids == prev_set:
                    is_exact_repeat = True
                    continue

                sym_diff = len(matched_patient_ids ^ prev_set)
                if 0 < sym_diff < self.k_threshold:
                    decision = GuardDecision(
                        allowed=False,
                        decision_code="BLOCKED_DIFFERENCING",
                        returned_count=None,
                        reason=(
                            f"Differencing attack blocked: combining this query with prior session query "
                            f"'{prev_label}' isolates fewer than {self.k_threshold} individuals "
                            f"(symmetric cohort difference < {self.k_threshold})."
                        ),
                        session_queries_used=state.query_attempts,
                        session_budget_limit=self.max_queries_per_session,
                    )
                    self._record_audit(session_id, query_label, filters, decision)
                    return decision

            # Safe to release aggregate count
            if not is_exact_repeat:
                state.approved_cohorts.append((query_label, matched_patient_ids))

            decision = GuardDecision(
                allowed=True,
                decision_code="ALLOWED",
                returned_count=count,
                reason=f"Aggregate count released (k >= {self.k_threshold}, differencing checks passed).",
                session_queries_used=state.query_attempts,
                session_budget_limit=self.max_queries_per_session,
            )
            self._record_audit(session_id, query_label, filters, decision)
            return decision

    def _record_audit(
        self,
        session_id: str,
        query_label: str,
        filters: Dict[str, Any],
        decision: GuardDecision,
    ) -> None:
        self._audit_log.append(
            {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "session_id": session_id,
                "query_label": query_label,
                "filters": filters,
                "decision_code": decision.decision_code,
                "allowed": decision.allowed,
                "returned_count": decision.returned_count,
                "reason": decision.reason,
            }
        )
        # Keep recent 500 audit events in memory
        if len(self._audit_log) > 500:
            self._audit_log = self._audit_log[-500:]

    def get_audit_log(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._lock:
            return list(reversed(self._audit_log[-limit:]))

    def reset_session(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)
