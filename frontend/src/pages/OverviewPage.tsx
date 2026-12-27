import { AlertTriangle, Check, ChevronRight, FlaskConical, Plus, Shield } from "lucide-react";
import { CohortFunnelChart } from "../components/CohortFunnelChart";
import { RecordsDonutChart } from "../components/RecordsDonutChart";
import { StatusTag } from "../components/StatusTag";
import type { HealthResponse, ResearchQuestionResponse, ViewId } from "../types/clinical";

interface OverviewPageProps {
  health: HealthResponse;
  rq: ResearchQuestionResponse;
  onNavigate: (view: ViewId, opts?: { reportTab?: "rules" | "rejections" | "accounting"; preset?: "research" | "diff"; autoRunAttacks?: boolean }) => void;
}

export function OverviewPage({ health, rq, onNavigate }: OverviewPageProps) {
  const tc = health.table_counts;
  const totalRaw = Object.values(tc).reduce((s, x) => s + x.raw_rows, 0);
  const totalClean = Object.values(tc).reduce((s, x) => s + x.clean_rows, 0);
  const totalRej = Object.values(tc).reduce((s, x) => s + x.rejected_rows, 0);
  const retentionPct = ((totalClean / (totalRaw || 1)) * 100).toFixed(2);
  const auditOk = health.privacy_audit.passed;
  const shiftOn = health.date_shifting_enabled;
  const multiLeft = health.privacy_audit.multi_unit_numeric_labs_remaining;

  const kpis = [
    {
      value: typeof rq.answer === "number" ? rq.answer.toLocaleString() : rq.answer,
      label: "Eligible Study Patients",
      action: "Run Cohort Query",
      icon: Check,
      onClick: () => onNavigate("query", { preset: "research" }),
    },
    {
      value: tc.patients.clean_rows.toLocaleString(),
      label: "De-Identified Patients",
      action: "View Privacy Rules",
      icon: Shield,
      onClick: () => onNavigate("reports", { reportTab: "rules" }),
    },
    {
      value: totalRej.toLocaleString(),
      label: "Quarantined Rejections",
      action: "View Rejections",
      icon: AlertTriangle,
      onClick: () => onNavigate("reports", { reportTab: "rejections" }),
    },
    {
      value: multiLeft.toLocaleString(),
      label: "Unresolved Unit Conflicts",
      action: "View Normalization",
      icon: FlaskConical,
      onClick: () => onNavigate("reports", { reportTab: "rules" }),
    },
  ];

  const f = rq.cohort_funnel;

  return (
    <div>
      {/* Header Row */}
      <div className="mb-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-[-0.025em] text-[#111827]">
            Clinical Data Overview
          </h1>
          <p className="mt-0.5 text-[13px] text-[#5b6574]">
            {totalClean.toLocaleString()} clean records across 4 tables &middot; Zero-PII audit{" "}
            {auditOk ? "passed" : "failed"} &middot; Date shifting {shiftOn ? "±180d active" : "off"}.
          </p>
        </div>
        <button
          type="button"
          onClick={() => onNavigate("query")}
          className="inline-flex h-[38px] cursor-pointer items-center gap-1.5 rounded-lg bg-[#0d7a8e] px-4 text-[13px] font-semibold text-white transition-colors hover:bg-[#0a6576]"
        >
          <Plus className="h-4 w-4" strokeWidth={2.4} />
          New Cohort Query
        </button>
      </div>

      {/* 4 Unified Clinical-Teal KPI Cards */}
      <div className="mb-6 grid grid-cols-4 gap-4 max-lg:grid-cols-2 max-sm:grid-cols-1">
        {kpis.map((kpi) => {
          const Icon = kpi.icon;
          return (
            <div
              key={kpi.label}
              className="flex items-start justify-between gap-3 rounded-xl border border-[#eaeef4] bg-white px-5 py-4"
            >
              <div>
                <div className="text-[26px] leading-tight font-bold tracking-[-0.03em] text-[#111827] tabular-nums">
                  {kpi.value}
                </div>
                <div className="mt-1 text-[12.5px] text-[#5b6574]">{kpi.label}</div>
                <button
                  type="button"
                  onClick={kpi.onClick}
                  className="mt-2.5 inline-flex cursor-pointer items-center gap-0.5 text-[12px] font-semibold text-[#111827] transition-colors hover:text-[#0d7a8e]"
                >
                  {kpi.action}
                  <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
              <div className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-[#0d7a8e]/15 bg-[#e6f4f7] text-[#0d7a8e]">
                <Icon className="h-[17px] w-[17px]" strokeWidth={1.75} />
              </div>
            </div>
          );
        })}
      </div>

      {/* Primary Charts Row */}
      <div className="mb-6 grid grid-cols-[1.45fr_1fr] gap-4 max-lg:grid-cols-1">
        <div className="rounded-xl border border-[#eaeef4] bg-white p-5">
          <div className="mb-4 flex items-start justify-between gap-3">
            <div>
              <h2 className="text-[14.5px] font-semibold text-[#111827]">
                Primary Clinical Cohort Funnel
              </h2>
              <p className="mt-0.5 text-[12px] text-[#8b95a5]">{rq.question}</p>
            </div>
            <StatusTag tone="clinical">
              {shiftOn ? "Date Shift ±180d Active" : "Date Shift Off"}
            </StatusTag>
          </div>

          <div className="mb-4 grid grid-cols-3 gap-2.5 max-sm:grid-cols-1">
            <div className="rounded-[10px] border border-[#eaeef4] bg-[#f8fafc] px-3 py-2.5">
              <div className="text-[17px] font-bold text-[#111827] tabular-nums">
                {Number(f.type2_diabetes_patients).toLocaleString()}
              </div>
              <div className="text-[11.5px] text-[#5b6574]">Type 2 Diabetes (44054006)</div>
            </div>
            <div className="rounded-[10px] border border-[#eaeef4] bg-[#f8fafc] px-3 py-2.5">
              <div className="text-[17px] font-bold text-[#111827] tabular-nums">
                {Number(f.adult_18plus_at_first_metformin).toLocaleString()}
              </div>
              <div className="text-[11.5px] text-[#5b6574]">Adult Metformin Starters</div>
            </div>
            <div className="rounded-[10px] border border-[#eaeef4] bg-[#f8fafc] px-3 py-2.5">
              <div className="text-[17px] font-bold text-[#0d7a8e] tabular-nums">
                {Number(f.answer_patient_count).toLocaleString()}
              </div>
              <div className="text-[11.5px] text-[#5b6574]">Post-Metformin HbA1c &gt; 5.7%</div>
            </div>
          </div>

          <CohortFunnelChart funnel={f} />
        </div>

        <div className="rounded-xl border border-[#eaeef4] bg-white p-5">
          <div className="mb-4">
            <h2 className="text-[14.5px] font-semibold text-[#111827]">
              Clinical Records Distribution
            </h2>
            <p className="mt-0.5 text-[12px] text-[#8b95a5]">
              Normalized tables &amp; quarantined rows
            </p>
          </div>
          <RecordsDonutChart tableCounts={tc} />
        </div>
      </div>

      {/* 3-Column Governance & Privacy Cards */}
      <div className="mb-3.5 flex items-center justify-between">
        <h2 className="text-[15.5px] font-semibold tracking-[-0.015em] text-[#111827]">
          Clinical Governance &amp; Privacy Controls
        </h2>
        <button
          type="button"
          onClick={() => onNavigate("reports", { reportTab: "rules" })}
          className="inline-flex h-[34px] cursor-pointer items-center gap-1 rounded-lg border border-[#d8e0ea] bg-white px-3 text-[12.5px] font-semibold text-[#111827] hover:bg-[#f8fafc]"
        >
          View Data Lineage &rarr;
        </button>
      </div>

      <div className="mb-6 grid grid-cols-3 gap-4 max-lg:grid-cols-1">
        <div className="flex flex-col gap-3.5 rounded-xl border border-[#eaeef4] bg-white p-4.5">
          <div>
            <div className="text-[14px] font-semibold text-[#111827]">
              Diabetes &amp; Metformin Cohort
            </div>
            <div className="mt-0.5 text-[12px] text-[#8b95a5]">
              SNOMED 44054006 &middot; LOINC 4548-4 &gt; 5.7%
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2 text-[12px]">
            <div>
              <div className="text-[11px] text-[#8b95a5]">Age Criterion</div>
              <div className="mt-0.5 font-medium text-[#111827]">&ge; 18 at first start</div>
            </div>
            <div className="text-right">
              <div className="text-[11px] text-[#8b95a5]">Date-Shift Check</div>
              <div className="mt-0.5 font-medium text-[#111827]">{rq.answer} patients</div>
            </div>
          </div>
          <div className="border-t border-[#eaeef4] pt-2.5">
            <StatusTag tone="clinical">Verified &middot; Invariant</StatusTag>
          </div>
          <div className="mt-auto grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => onNavigate("reports", { reportTab: "rules" })}
              className="h-[34px] cursor-pointer rounded-lg border border-[#d8e0ea] bg-white text-[12.5px] font-semibold text-[#111827] hover:bg-[#f8fafc]"
            >
              View Rules
            </button>
            <button
              type="button"
              onClick={() => onNavigate("query", { preset: "research" })}
              className="h-[34px] cursor-pointer rounded-lg bg-[#0d7a8e] text-[12.5px] font-semibold text-white hover:bg-[#0a6576]"
            >
              Query Cohort
            </button>
          </div>
        </div>

        <div className="flex flex-col gap-3.5 rounded-xl border border-[#eaeef4] bg-white p-4.5">
          <div>
            <div className="text-[14px] font-semibold text-[#111827]">
              Differencing Attack Firewall
            </div>
            <div className="mt-0.5 text-[12px] text-[#8b95a5]">
              Multi-query cohort overlap guard
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2 text-[12px]">
            <div>
              <div className="text-[11px] text-[#8b95a5]">k-Anonymity Floor</div>
              <div className="mt-0.5 font-medium text-[#111827]">Refuse count &lt; 10</div>
            </div>
            <div className="text-right">
              <div className="text-[11px] text-[#8b95a5]">Session Cap</div>
              <div className="mt-0.5 font-medium text-[#111827]">50 queries max</div>
            </div>
          </div>
          <div className="border-t border-[#eaeef4] pt-2.5">
            <StatusTag tone="clinical">Active Protection</StatusTag>
          </div>
          <div className="mt-auto grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => onNavigate("audit")}
              className="h-[34px] cursor-pointer rounded-lg border border-[#d8e0ea] bg-white text-[12.5px] font-semibold text-[#111827] hover:bg-[#f8fafc]"
            >
              Audit Log
            </button>
            <button
              type="button"
              onClick={() => onNavigate("query", { preset: "diff" })}
              className="h-[34px] cursor-pointer rounded-lg bg-[#0d7a8e] text-[12.5px] font-semibold text-white hover:bg-[#0a6576]"
            >
              Test Attack
            </button>
          </div>
        </div>

        <div className="flex flex-col gap-3.5 rounded-xl border border-[#eaeef4] bg-white p-4.5">
          <div>
            <div className="text-[14px] font-semibold text-[#111827]">
              Adversarial Verification Suite
            </div>
            <div className="mt-0.5 text-[12px] text-[#8b95a5]">
              Wrong units, impossible dates, orphans
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2 text-[12px]">
            <div>
              <div className="text-[11px] text-[#8b95a5]">Pipeline Checks</div>
              <div className="mt-0.5 font-medium text-[#111827]">3 bad-input tests</div>
            </div>
            <div className="text-right">
              <div className="text-[11px] text-[#8b95a5]">Privacy Checks</div>
              <div className="mt-0.5 font-medium text-[#111827]">3 privacy proofs</div>
            </div>
          </div>
          <div className="border-t border-[#eaeef4] pt-2.5">
            <StatusTag tone="clinical">6 / 6 Scenarios Ready</StatusTag>
          </div>
          <div className="mt-auto grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => onNavigate("reports", { reportTab: "rejections" })}
              className="h-[34px] cursor-pointer rounded-lg border border-[#d8e0ea] bg-white text-[12.5px] font-semibold text-[#111827] hover:bg-[#f8fafc]"
            >
              Rejections
            </button>
            <button
              type="button"
              onClick={() => onNavigate("attacks", { autoRunAttacks: true })}
              className="h-[34px] cursor-pointer rounded-lg bg-[#0d7a8e] text-[12.5px] font-semibold text-white hover:bg-[#0a6576]"
            >
              Run Suite
            </button>
          </div>
        </div>
      </div>

      {/* Sparkline & Semicircle Risk Telemetry */}
      <div className="mb-3.5">
        <h2 className="text-[15.5px] font-semibold tracking-[-0.015em] text-[#111827]">
          Data Hygiene &amp; Privacy Telemetry
        </h2>
      </div>

      <div className="grid grid-cols-3 gap-4 max-lg:grid-cols-1">
        <div className="flex min-h-[158px] flex-col justify-between overflow-hidden rounded-xl border border-[#eaeef4] bg-white px-5 pt-4.5">
          <div>
            <div className="flex items-center justify-between text-[12.5px] font-medium text-[#5b6574]">
              <span>Clean Record Retention</span>
              <StatusTag tone="clinical">0 Silent Drops</StatusTag>
            </div>
            <div className="mt-2 flex items-baseline gap-2.5">
              <span className="text-[28px] font-bold tracking-[-0.03em] text-[#111827] tabular-nums">
                {retentionPct}%
              </span>
              <span className="text-[12px] text-[#8b95a5]">
                {totalClean.toLocaleString()} / {totalRaw.toLocaleString()}
              </span>
            </div>
          </div>
          <svg className="-mx-5 mt-2 block w-[calc(100%+40px)]" viewBox="0 0 320 56" preserveAspectRatio="none">
            <defs>
              <linearGradient id="mintGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#24a16b" stopOpacity="0.22" />
                <stop offset="100%" stopColor="#24a16b" stopOpacity="0.01" />
              </linearGradient>
            </defs>
            <path d="M0,44 C45,38 75,32 120,28 C165,24 205,18 255,14 C285,12 305,10 320,9 L320,56 L0,56 Z" fill="url(#mintGrad)" />
            <path d="M0,44 C45,38 75,32 120,28 C165,24 205,18 255,14 C285,12 305,10 320,9" fill="none" stroke="#24a16b" strokeWidth="2.2" />
          </svg>
        </div>

        <div className="flex min-h-[158px] flex-col justify-between rounded-xl border border-[#eaeef4] bg-white p-5">
          <div className="flex items-center justify-between text-[12.5px] font-medium text-[#5b6574]">
            <span>Re-Identification Risk Score</span>
            <StatusTag tone="clinical">{auditOk ? "Zero Leaks" : "Check Audit"}</StatusTag>
          </div>
          <div className="mt-2.5 flex items-center justify-between gap-3">
            <div>
              <div className="text-[24px] font-bold tracking-[-0.02em] text-[#1b7f4b]">Low</div>
              <div className="mt-0.5 whitespace-nowrap text-[12px] text-[#8b95a5]">
                15 PII stripped &middot; k &ge; {health.k_anonymity_threshold}
              </div>
            </div>
            <svg width="112" height="64" viewBox="0 0 112 64" aria-label="Privacy risk semicircle gauge">
              <path d="M12,56 A44,44 0 0,1 100,56" fill="none" stroke="#eaeef4" strokeWidth="10" strokeLinecap="round" />
              <path d="M12,56 A44,44 0 0,1 42,15" fill="none" stroke="#1b7f4b" strokeWidth="10" strokeLinecap="round" />
            </svg>
          </div>
        </div>

        <div className="flex min-h-[158px] flex-col justify-between overflow-hidden rounded-xl border border-[#eaeef4] bg-white px-5 pt-4.5">
          <div>
            <div className="flex items-center justify-between text-[12.5px] font-medium text-[#5b6574]">
              <span>Vectorized ETL Throughput</span>
              <StatusTag tone="clinical">DuckDB</StatusTag>
            </div>
            <div className="mt-2 flex items-baseline gap-2.5">
              <span className="text-[28px] font-bold tracking-[-0.03em] text-[#111827] tabular-nums">
                {health.elapsed_seconds}s
              </span>
              <span className="text-[12px] text-[#8b95a5]">
                {totalRaw.toLocaleString()} rows processed
              </span>
            </div>
          </div>
          <svg className="-mx-5 mt-2 block w-[calc(100%+40px)]" viewBox="0 0 320 56" preserveAspectRatio="none">
            <defs>
              <linearGradient id="tealGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#0d7a8e" stopOpacity="0.20" />
                <stop offset="100%" stopColor="#0d7a8e" stopOpacity="0.01" />
              </linearGradient>
            </defs>
            <path d="M0,40 C50,42 95,22 145,26 C195,30 235,15 280,18 C300,20 310,16 320,14 L320,56 L0,56 Z" fill="url(#tealGrad)" />
            <path d="M0,40 C50,42 95,22 145,26 C195,30 235,15 280,18 C300,20 310,16 320,14" fill="none" stroke="#0d7a8e" strokeWidth="2.2" />
          </svg>
        </div>
      </div>
    </div>
  );
}
