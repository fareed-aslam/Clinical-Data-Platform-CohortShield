import { useEffect, useState } from "react";
import { clinicalApi } from "../api/client";
import { StatusTag } from "../components/StatusTag";
import type { CatalogResponse, CohortQueryRequest, CohortQueryResponse } from "../types/clinical";

interface CohortQueryPageProps {
  catalog: CatalogResponse | null;
  initialPreset?: "research" | "diff" | null;
  onPresetConsumed: () => void;
  onAuditChanged: () => void;
}

type QueryResultView =
  | { kind: "single"; status: number; data: CohortQueryResponse }
  | {
      kind: "diff";
      r1: { status: number; data: CohortQueryResponse };
      r2: { status: number; data: CohortQueryResponse };
    }
  | { kind: "reset"; sessionId: string }
  | null;

export function CohortQueryPage({
  catalog,
  initialPreset,
  onPresetConsumed,
  onAuditChanged,
}: CohortQueryPageProps) {
  const [sessionId, setSessionId] = useState("researcher-1");
  const [diagnosisCode, setDiagnosisCode] = useState("44054006");
  const [drugName, setDrugName] = useState("metformin");
  const [labCode, setLabCode] = useState("4548-4");
  const [labOp, setLabOp] = useState<">" | ">=" | "<" | "<=" | "=">(">");
  const [labValue, setLabValue] = useState("5.7");
  const [minAge, setMinAge] = useState("18");
  const [gender, setGender] = useState<"" | "M" | "F">("");
  const [minBirthYear, setMinBirthYear] = useState("");
  const [maxBirthYear, setMaxBirthYear] = useState("");
  const [excludeBirthYear, setExcludeBirthYear] = useState("");
  const [labAfterFirstDrug, setLabAfterFirstDrug] = useState(true);

  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<QueryResultView>(null);

  const runPayload = async (payload: CohortQueryRequest) => {
    setLoading(true);
    try {
      const res = await clinicalApi.queryCohort(payload);
      setResult({ kind: "single", status: res.status, data: res.data });
      onAuditChanged();
    } finally {
      setLoading(false);
    }
  };

  const runCurrentForm = () => {
    const payload: CohortQueryRequest = {
      session_id: sessionId.trim() || "researcher-1",
      diagnosis_code: diagnosisCode.trim() || null,
      drug_name: drugName.trim() || null,
      lab_code: labCode.trim() || null,
      lab_operator: labOp,
      lab_value: labValue.trim() === "" ? null : Number(labValue),
      lab_after_first_drug: labAfterFirstDrug,
      min_age_at_first_drug: minAge.trim() === "" ? null : Number(minAge),
      gender: gender || null,
      min_birth_year: minBirthYear.trim() === "" ? null : Number(minBirthYear),
      max_birth_year: maxBirthYear.trim() === "" ? null : Number(maxBirthYear),
      exclude_birth_year: excludeBirthYear.trim() === "" ? null : Number(excludeBirthYear),
    };
    void runPayload(payload);
  };

  const applyPreset = (preset: "research" | "diabetes" | "singleout") => {
    setDiagnosisCode("");
    setDrugName("");
    setLabCode("");
    setLabValue("");
    setMinAge("");
    setGender("");
    setMinBirthYear("");
    setMaxBirthYear("");
    setExcludeBirthYear("");
    setLabAfterFirstDrug(false);

    if (preset === "research") {
      setDiagnosisCode("44054006");
      setDrugName("metformin");
      setLabCode("4548-4");
      setLabOp(">");
      setLabValue("5.7");
      setMinAge("18");
      setLabAfterFirstDrug(true);
    } else if (preset === "diabetes") {
      setDiagnosisCode("44054006");
    } else {
      setDiagnosisCode("44054006");
      setMinBirthYear("1945");
      setMaxBirthYear("1945");
      setGender("M");
    }
  };

  const runDifferencingDemo = async () => {
    const sid = `diff-${Math.floor(Math.random() * 9000 + 1000)}`;
    setSessionId(sid);
    setLoading(true);
    try {
      const r1 = await clinicalApi.queryCohort({
        session_id: sid,
        query_label: "All Type 2 Diabetes",
        diagnosis_code: "44054006",
      });
      const r2 = await clinicalApi.queryCohort({
        session_id: sid,
        query_label: "T2D Except Born 1957",
        diagnosis_code: "44054006",
        exclude_birth_year: 1957,
      });
      setResult({ kind: "diff", r1, r2 });
      onAuditChanged();
    } finally {
      setLoading(false);
    }
  };

  const handleReset = async () => {
    const sid = sessionId.trim() || "researcher-1";
    await clinicalApi.resetSession(sid);
    setResult({ kind: "reset", sessionId: sid });
  };

  useEffect(() => {
    if (!initialPreset) return;
    if (initialPreset === "research") {
      applyPreset("research");
      void runPayload({
        session_id: "researcher-1",
        diagnosis_code: "44054006",
        drug_name: "metformin",
        lab_code: "4548-4",
        lab_operator: ">",
        lab_value: 5.7,
        lab_after_first_drug: true,
        min_age_at_first_drug: 18,
      });
    } else if (initialPreset === "diff") {
      void runDifferencingDemo();
    }
    onPresetConsumed();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialPreset]);

  return (
    <div>
      <div className="mb-5">
        <h1 className="text-[22px] font-semibold tracking-[-0.025em] text-[#111827]">
          Cohort Query Studio
        </h1>
        <p className="mt-0.5 text-[13px] text-[#5b6574]">
          Aggregate patient counts only &middot; Counts under 10 and differencing overlaps are
          refused with HTTP 403.
        </p>
      </div>

      <div className="grid grid-cols-[1.45fr_0.9fr] items-start gap-4.5 max-lg:grid-cols-1">
        <div className="rounded-xl border border-[#eaeef4] bg-white p-5">
          <div className="mb-4 flex items-start justify-between gap-3">
            <div>
              <h2 className="text-[14.5px] font-semibold text-[#111827]">
                Cohort Filter Parameters
              </h2>
              <p className="mt-0.5 text-[12px] text-[#8b95a5]">
                Query by SNOMED diagnosis, normalized INN drug, LOINC lab threshold, and
                demographics
              </p>
            </div>
            <StatusTag tone="clinical">k &ge; 10 Enforced</StatusTag>
          </div>

          <div className="mb-4 flex flex-wrap gap-2 border-b border-[#eaeef4] pb-3.5">
            <button
              type="button"
              onClick={() => applyPreset("research")}
              className="h-[34px] cursor-pointer rounded-lg border border-[#d8e0ea] bg-white px-3 text-[12.5px] font-semibold text-[#111827] hover:bg-[#f8fafc]"
            >
              Research Question
            </button>
            <button
              type="button"
              onClick={() => applyPreset("diabetes")}
              className="h-[34px] cursor-pointer rounded-lg border border-[#d8e0ea] bg-white px-3 text-[12.5px] font-semibold text-[#111827] hover:bg-[#f8fafc]"
            >
              Type 2 Diabetes
            </button>
            <button
              type="button"
              onClick={() => applyPreset("singleout")}
              className="h-[34px] cursor-pointer rounded-lg border border-[#efcaca] bg-[#fdf2f2] px-3 text-[12.5px] font-semibold text-[#b94a48] hover:bg-[#fae4e4]"
            >
              Test: Single-Out (&lt;10)
            </button>
            <button
              type="button"
              onClick={() => void runDifferencingDemo()}
              className="h-[34px] cursor-pointer rounded-lg border border-[#efcaca] bg-[#fdf2f2] px-3 text-[12.5px] font-semibold text-[#b94a48] hover:bg-[#fae4e4]"
            >
              Test: 2-Query Differencing
            </button>
            <button
              type="button"
              onClick={() => void handleReset()}
              className="h-[34px] cursor-pointer rounded-lg border border-[#d8e0ea] bg-white px-3 text-[12.5px] font-semibold text-[#111827] hover:bg-[#f8fafc]"
            >
              Reset Session
            </button>
          </div>

          <div className="mb-4 grid grid-cols-3 gap-3 max-sm:grid-cols-1">
            <Field label="Session ID">
              <input value={sessionId} onChange={(e) => setSessionId(e.target.value)} />
            </Field>
            <Field label="Diagnosis (SNOMED)">
              <input value={diagnosisCode} onChange={(e) => setDiagnosisCode(e.target.value)} placeholder="44054006" />
            </Field>
            <Field label="Generic Drug (INN)">
              <input value={drugName} onChange={(e) => setDrugName(e.target.value)} placeholder="metformin" />
            </Field>
            <Field label="Lab Code (LOINC)">
              <input value={labCode} onChange={(e) => setLabCode(e.target.value)} placeholder="4548-4" />
            </Field>
            <Field label="Operator">
              <select value={labOp} onChange={(e) => setLabOp(e.target.value as typeof labOp)}>
                <option value=">">&gt;</option>
                <option value=">=">&gt;=</option>
                <option value="<">&lt;</option>
                <option value="<=">&lt;=</option>
                <option value="=">=</option>
              </select>
            </Field>
            <Field label="Lab Value (Canonical Unit)">
              <input type="number" step="0.1" value={labValue} onChange={(e) => setLabValue(e.target.value)} />
            </Field>
            <Field label="Min Age at First Drug">
              <input type="number" value={minAge} onChange={(e) => setMinAge(e.target.value)} />
            </Field>
            <Field label="Gender">
              <select value={gender} onChange={(e) => setGender(e.target.value as typeof gender)}>
                <option value="">Any</option>
                <option value="M">Male (M)</option>
                <option value="F">Female (F)</option>
              </select>
            </Field>
            <Field label="Min Birth Year">
              <input type="number" value={minBirthYear} onChange={(e) => setMinBirthYear(e.target.value)} placeholder="Optional" />
            </Field>
            <Field label="Max Birth Year">
              <input type="number" value={maxBirthYear} onChange={(e) => setMaxBirthYear(e.target.value)} placeholder="Optional" />
            </Field>
            <Field label="Exclude Birth Year">
              <input type="number" value={excludeBirthYear} onChange={(e) => setExcludeBirthYear(e.target.value)} placeholder="Differencing test" />
            </Field>
            <label className="flex cursor-pointer items-center gap-2 pt-5 text-[12.5px] text-[#5b6574]">
              <input
                type="checkbox"
                checked={labAfterFirstDrug}
                onChange={(e) => setLabAfterFirstDrug(e.target.checked)}
                className="h-4 w-4 accent-[#0d7a8e]"
              />
              Lab strictly after first drug date
            </label>
          </div>

          <button
            type="button"
            disabled={loading}
            onClick={runCurrentForm}
            className="h-[38px] cursor-pointer rounded-lg bg-[#0d7a8e] px-4 text-[13px] font-semibold text-white transition-colors hover:bg-[#0a6576] disabled:opacity-55"
          >
            {loading ? "Running Query..." : "Run Cohort Query"}
          </button>

          {result?.kind === "reset" && (
            <div className="mt-4 rounded-xl border border-[#eaeef4] bg-[#f8fafc] px-4 py-3 text-[13px] text-[#5b6574]">
              Session <span className="font-mono text-[#111827]">{result.sessionId}</span> privacy
              state reset.
            </div>
          )}

          {result?.kind === "single" && (
            <div
              className={`mt-4 rounded-xl border border-[#eaeef4] border-l-[3px] bg-white px-4.5 py-4 ${
                result.data.allowed ? "border-l-[#1b7f4b]" : "border-l-[#b94a48]"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <StatusTag tone={result.data.allowed ? "clinical" : "danger"}>
                  HTTP {result.status} &middot; {result.data.decision_code}
                </StatusTag>
                <span className="font-mono text-[12px] text-[#8b95a5]">
                  Budget {result.data.session_queries_used}/{result.data.session_budget_limit}
                </span>
              </div>
              <div
                className={`mt-2 font-mono text-[26px] font-bold ${
                  result.data.allowed ? "text-[#1b7f4b]" : "text-[#b94a48]"
                }`}
              >
                {result.data.allowed
                  ? `${result.data.patient_count?.toLocaleString()} patients`
                  : "REFUSED (Count Hidden)"}
              </div>
              <p className="mt-1 text-[12.5px] text-[#5b6574]">{result.data.reason}</p>
            </div>
          )}

          {result?.kind === "diff" && (
            <div className="mt-4 grid grid-cols-2 gap-3 max-sm:grid-cols-1">
              <div className="rounded-xl border border-[#eaeef4] border-l-[3px] border-l-[#1b7f4b] bg-white px-4 py-3.5">
                <StatusTag tone="clinical">
                  Q1 &middot; HTTP {result.r1.status} &middot; {result.r1.data.decision_code}
                </StatusTag>
                <div className="mt-2 font-mono text-[26px] font-bold text-[#1b7f4b]">
                  {result.r1.data.patient_count?.toLocaleString()}
                </div>
                <p className="mt-1 text-[12.5px] text-[#5b6574]">
                  All Type 2 Diabetes patients (k &ge; 10, released).
                </p>
              </div>
              <div
                className={`rounded-xl border border-[#eaeef4] border-l-[3px] bg-white px-4 py-3.5 ${
                  result.r2.data.allowed ? "border-l-[#1b7f4b]" : "border-l-[#b94a48]"
                }`}
              >
                <StatusTag tone={result.r2.data.allowed ? "clinical" : "danger"}>
                  Q2 &middot; HTTP {result.r2.status} &middot; {result.r2.data.decision_code}
                </StatusTag>
                <div
                  className={`mt-2 font-mono text-[26px] font-bold ${
                    result.r2.data.allowed ? "text-[#1b7f4b]" : "text-[#b94a48]"
                  }`}
                >
                  {result.r2.data.allowed
                    ? result.r2.data.patient_count?.toLocaleString()
                    : "BLOCKED"}
                </div>
                <p className="mt-1 text-[12.5px] text-[#5b6574]">
                  T2D excluding birth year 1957. {result.r2.data.reason}
                </p>
              </div>
            </div>
          )}
        </div>

        {/* Safe Code Catalog */}
        <div className="rounded-xl border border-[#eaeef4] bg-white p-5">
          <div className="mb-3.5">
            <h2 className="text-[14.5px] font-semibold text-[#111827]">Safe Code Catalog</h2>
            <p className="mt-0.5 text-[12px] text-[#8b95a5]">
              Only codes with &ge; 10 patients displayed
            </p>
          </div>

          <div className="mb-3.5 max-h-[220px] overflow-auto rounded-[10px] border border-[#eaeef4]">
            <table className="w-full border-collapse text-[12.5px]">
              <thead>
                <tr className="bg-[#f8fafc] text-left text-[11px] font-semibold uppercase tracking-[0.04em] text-[#8b95a5]">
                  <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">
                    Generic Drug
                  </th>
                  <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5 text-right">
                    Patients
                  </th>
                </tr>
              </thead>
              <tbody>
                {catalog?.drugs.slice(0, 12).map((d) => (
                  <tr key={d.generic_drug_name} className="border-b border-[#eaeef4] last:border-b-0">
                    <td className="px-3.5 py-2 font-mono text-[12px] text-[#111827]">
                      {d.generic_drug_name}
                    </td>
                    <td className="px-3.5 py-2 text-right font-mono text-[12px] text-[#111827]">
                      {d.patients.toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="max-h-[220px] overflow-auto rounded-[10px] border border-[#eaeef4]">
            <table className="w-full border-collapse text-[12.5px]">
              <thead>
                <tr className="bg-[#f8fafc] text-left text-[11px] font-semibold uppercase tracking-[0.04em] text-[#8b95a5]">
                  <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">
                    SNOMED
                  </th>
                  <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">
                    Diagnosis
                  </th>
                  <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5 text-right">
                    Patients
                  </th>
                </tr>
              </thead>
              <tbody>
                {catalog?.diagnoses.slice(0, 12).map((d) => (
                  <tr key={d.code} className="border-b border-[#eaeef4] last:border-b-0">
                    <td className="px-3.5 py-2 font-mono text-[12px] text-[#111827]">{d.code}</td>
                    <td className="px-3.5 py-2 text-[#111827]">{d.description}</td>
                    <td className="px-3.5 py-2 text-right font-mono text-[12px] text-[#111827]">
                      {d.patients.toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="[&_input]:h-9 [&_input]:w-full [&_input]:rounded-lg [&_input]:border [&_input]:border-[#d8e0ea] [&_input]:bg-white [&_input]:px-2.5 [&_input]:text-[13px] [&_input]:outline-none [&_input:focus]:border-[#0d7a8e] [&_select]:h-9 [&_select]:w-full [&_select]:rounded-lg [&_select]:border [&_select]:border-[#d8e0ea] [&_select]:bg-white [&_select]:px-2.5 [&_select]:text-[13px] [&_select]:outline-none [&_select:focus]:border-[#0d7a8e]">
      <label className="mb-1 block text-[12px] font-medium text-[#5b6574]">{label}</label>
      {children}
    </div>
  );
}
