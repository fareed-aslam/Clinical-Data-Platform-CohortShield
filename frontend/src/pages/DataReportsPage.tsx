import { useEffect, useState } from "react";
import { StatusTag } from "../components/StatusTag";
import type { HealthResponse, NormalizationMetric, RejectionsResponse } from "../types/clinical";

export type ReportTab = "rules" | "rejections" | "accounting";

interface DataReportsPageProps {
  health: HealthResponse;
  metrics: NormalizationMetric[];
  rejections: RejectionsResponse | null;
  initialTab?: ReportTab;
}

export function DataReportsPage({
  health,
  metrics,
  rejections,
  initialTab = "rules",
}: DataReportsPageProps) {
  const [tab, setTab] = useState<ReportTab>(initialTab);

  useEffect(() => {
    setTab(initialTab);
  }, [initialTab]);

  const tabs: { id: ReportTab; label: string }[] = [
    { id: "rules", label: "Normalization Rules" },
    { id: "rejections", label: "Quarantined Rejections" },
    { id: "accounting", label: "Source File Accounting" },
  ];

  return (
    <div>
      <div className="mb-5">
        <h1 className="text-[22px] font-semibold tracking-[-0.025em] text-[#111827]">
          Data Reports &amp; Lineage
        </h1>
        <p className="mt-0.5 text-[13px] text-[#5b6574]">
          Exact row impact of every normalization rule and PII-redacted quarantine log for rejected
          rows.
        </p>
      </div>

      <div className="mb-5 flex gap-5 border-b border-[#eaeef4]">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`-mb-px cursor-pointer border-b-2 px-0.5 py-2.5 text-[13.5px] transition-colors ${
              tab === t.id
                ? "border-[#0d7a8e] font-semibold text-[#0d7a8e]"
                : "border-transparent font-medium text-[#5b6574] hover:text-[#111827]"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "rules" && (
        <div className="rounded-xl border border-[#eaeef4] bg-white p-5">
          <div className="max-h-[460px] overflow-auto rounded-[10px] border border-[#eaeef4]">
            <table className="w-full border-collapse text-[12.5px]">
              <thead>
                <tr className="text-left text-[11px] font-semibold uppercase tracking-[0.04em] text-[#8b95a5]">
                  <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">Table</th>
                  <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">Rule</th>
                  <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5 text-right">
                    Rows Affected
                  </th>
                  <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">
                    Explanation
                  </th>
                </tr>
              </thead>
              <tbody>
                {metrics.map((m) => (
                  <tr key={`${m.table}-${m.rule}`} className="border-b border-[#eaeef4] last:border-b-0">
                    <td className="px-3.5 py-2.5 font-mono text-[12px]">{m.table}</td>
                    <td className="px-3.5 py-2.5 font-mono text-[12px]">{m.rule}</td>
                    <td className="px-3.5 py-2.5 text-right font-mono text-[12px] font-semibold">
                      {m.rows_affected.toLocaleString()}
                    </td>
                    <td className="px-3.5 py-2.5 text-[#5b6574]">{m.explanation}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "rejections" && (
        <div className="rounded-xl border border-[#eaeef4] bg-white p-5">
          <div className="mb-4 flex items-start justify-between gap-3">
            <div>
              <h2 className="text-[14.5px] font-semibold text-[#111827]">
                Rejected Records Log (Zero Silent Drops)
              </h2>
              <p className="mt-0.5 text-[12px] text-[#8b95a5]">
                Every rejected row recorded with explicit reason and PII-redacted context
              </p>
            </div>
            <StatusTag tone="warn">
              {(rejections?.total_rejected ?? 0).toLocaleString()} logged
            </StatusTag>
          </div>
          <div className="max-h-[440px] overflow-auto rounded-[10px] border border-[#eaeef4]">
            <table className="w-full border-collapse text-[12.5px]">
              <thead>
                <tr className="text-left text-[11px] font-semibold uppercase tracking-[0.04em] text-[#8b95a5]">
                  <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">Table</th>
                  <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">Row #</th>
                  <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">Reason</th>
                  <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">
                    Detail &amp; Sanitized Context
                  </th>
                </tr>
              </thead>
              <tbody>
                {rejections?.samples.map((r, i) => (
                  <tr key={`${r.source_table}-${r.source_row_num}-${i}`} className="border-b border-[#eaeef4] last:border-b-0">
                    <td className="px-3.5 py-2.5 font-mono text-[12px]">{r.source_table}</td>
                    <td className="px-3.5 py-2.5 font-mono text-[12px]">{r.source_row_num}</td>
                    <td className="px-3.5 py-2.5">
                      <StatusTag tone="warn">{r.reason_code}</StatusTag>
                    </td>
                    <td className="px-3.5 py-2.5">
                      <div>{r.reason_detail}</div>
                      <div className="mt-0.5 font-mono text-[11.5px] text-[#8b95a5]">
                        {r.sanitized_context}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "accounting" && (
        <div className="rounded-xl border border-[#eaeef4] bg-white p-5">
          <div className="overflow-auto rounded-[10px] border border-[#eaeef4]">
            <table className="w-full border-collapse text-[12.5px]">
              <thead>
                <tr className="text-left text-[11px] font-semibold uppercase tracking-[0.04em] text-[#8b95a5]">
                  <th className="border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">Source CSV</th>
                  <th className="border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">Raw Rows</th>
                  <th className="border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">Clean Rows</th>
                  <th className="border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">Rejected</th>
                  <th className="border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">Retention</th>
                  <th className="border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">Status</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(health.table_counts).map(([tbl, c]) => {
                  const ret = ((c.clean_rows / (c.raw_rows || 1)) * 100).toFixed(2);
                  return (
                    <tr key={tbl} className="border-b border-[#eaeef4] last:border-b-0">
                      <td className="px-3.5 py-2.5 font-mono text-[12px]">{tbl}.csv</td>
                      <td className="px-3.5 py-2.5 font-mono text-[12px]">{c.raw_rows.toLocaleString()}</td>
                      <td className="px-3.5 py-2.5 font-mono text-[12px]">{c.clean_rows.toLocaleString()}</td>
                      <td className="px-3.5 py-2.5 font-mono text-[12px]">{c.rejected_rows.toLocaleString()}</td>
                      <td className="px-3.5 py-2.5 font-mono text-[12px]">{ret}%</td>
                      <td className="px-3.5 py-2.5">
                        <StatusTag tone={c.rejected_rows === 0 ? "clinical" : "warn"}>
                          {c.rejected_rows === 0 ? "Clean" : "Quarantined"}
                        </StatusTag>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
