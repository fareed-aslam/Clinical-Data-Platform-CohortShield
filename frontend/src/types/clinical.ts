export type ViewId = "overview" | "query" | "attacks" | "reports" | "audit";

export interface TableCount {
  raw_rows: number;
  clean_rows: number;
  rejected_rows: number;
}

export interface PrivacyAudit {
  passed: boolean;
  findings: string[];
  date_shifting_enabled: boolean;
  k_anonymity_threshold: number;
  multi_unit_numeric_labs_remaining: number;
  pseudonym_format: string;
}

export interface HealthResponse {
  status: string;
  k_anonymity_threshold: number;
  date_shifting_enabled: boolean;
  run_timestamp_utc: string;
  elapsed_seconds: number;
  table_counts: Record<"patients" | "conditions" | "medications" | "observations", TableCount>;
  privacy_audit: PrivacyAudit;
}

export interface ResearchQuestionResponse {
  question: string;
  answer: number | string;
  suppressed: boolean;
  cohort_funnel: {
    total_clean_patients: number | string;
    type2_diabetes_patients: number | string;
    metformin_patients: number | string;
    diabetes_and_metformin_patients: number | string;
    adult_18plus_at_first_metformin: number | string;
    answer_patient_count: number | string;
  };
  rules_applied: Record<string, string>;
}

export interface NormalizationMetric {
  stage: string;
  table: string;
  rule: string;
  rows_affected: number;
  explanation: string;
}

export interface RejectionSample {
  source_table: string;
  source_row_num: number;
  reason_code: string;
  reason_detail: string;
  sanitized_context: string;
}

export interface RejectionsResponse {
  total_rejected: number;
  by_reason: { source_table: string; reason_code: string; count: number }[];
  samples: RejectionSample[];
}

export interface CatalogResponse {
  diagnoses: { code: string; description: string; patients: number }[];
  drugs: { generic_drug_name: string; patients: number }[];
  labs: { code: string; description: string; unit: string; patients: number }[];
}

export interface CohortQueryRequest {
  session_id: string;
  query_label?: string | null;
  diagnosis_code?: string | null;
  drug_name?: string | null;
  lab_code?: string | null;
  lab_operator?: ">" | ">=" | "<" | "<=" | "=";
  lab_value?: number | null;
  lab_after_first_drug?: boolean;
  min_age_at_first_drug?: number | null;
  gender?: "M" | "F" | null;
  min_birth_year?: number | null;
  max_birth_year?: number | null;
  exclude_birth_year?: number | null;
}

export interface CohortQueryResponse {
  allowed: boolean;
  decision_code: string;
  patient_count: number | null;
  k_anonymity_threshold: number;
  reason: string;
  session_id: string;
  session_queries_used: number;
  session_budget_limit: number;
  filters_applied: Record<string, unknown>;
}

export interface AuditEvent {
  timestamp_utc: string;
  session_id: string;
  query_label: string;
  filters: Record<string, unknown>;
  decision_code: string;
  allowed: boolean;
  returned_count: number | null;
  reason: string;
}

export interface AttackScenario {
  id: string;
  name: string;
  injected: string;
  expected: string;
  observed: string;
  passed: boolean;
}

export interface AttackSuiteReport {
  all_passed: boolean;
  total_scenarios: number;
  passed_count: number;
  scenarios: AttackScenario[];
}
