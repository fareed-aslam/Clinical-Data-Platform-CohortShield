import { StatusTag } from "../components/StatusTag";
import type { AuditEvent } from "../types/clinical";

interface AuditTrailPageProps {
  events: AuditEvent[];
  onRefresh: () => void;
}

export function AuditTrailPage({ events, onRefresh }: AuditTrailPageProps) {
  return (
    <div>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-[-0.025em] text-[#111827]">
            Privacy Audit Trail
          </h1>
          <p className="mt-0.5 text-[13px] text-[#5b6574]">
            Live session log of all aggregate cohort queries and Differencing Firewall decisions
            (zero patient IDs logged).
          </p>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          className="h-[36px] cursor-pointer rounded-lg border border-[#d8e0ea] bg-white px-3.5 text-[13px] font-semibold text-[#111827] hover:bg-[#f8fafc]"
        >
          Refresh Log
        </button>
      </div>

      <div className="rounded-xl border border-[#eaeef4] bg-white p-5">
        <div className="max-h-[520px] overflow-auto rounded-[10px] border border-[#eaeef4]">
          <table className="w-full border-collapse text-[12.5px]">
            <thead>
              <tr className="text-left text-[11px] font-semibold uppercase tracking-[0.04em] text-[#8b95a5]">
                <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">
                  UTC Timestamp
                </th>
                <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">
                  Session
                </th>
                <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">
                  Decision
                </th>
                <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5 text-right">
                  Count
                </th>
                <th className="sticky top-0 border-b border-[#eaeef4] bg-[#f8fafc] px-3.5 py-2.5">
                  Reason &amp; Filters
                </th>
              </tr>
            </thead>
            <tbody>
              {events.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center text-[#8b95a5]">
                    No queries recorded in this server session yet.
                  </td>
                </tr>
              ) : (
                events.map((e, idx) => (
                  <tr key={`${e.timestamp_utc}-${idx}`} className="border-b border-[#eaeef4] last:border-b-0">
                    <td className="px-3.5 py-2.5 font-mono text-[12px]">
                      {e.timestamp_utc.replace("T", " ").slice(0, 19)}
                    </td>
                    <td className="px-3.5 py-2.5 font-mono text-[12px]">{e.session_id}</td>
                    <td className="px-3.5 py-2.5">
                      <StatusTag tone={e.allowed ? "clinical" : "danger"}>
                        {e.decision_code}
                      </StatusTag>
                    </td>
                    <td className="px-3.5 py-2.5 text-right font-mono text-[12px] font-semibold">
                      {e.returned_count === null ? "HIDDEN" : e.returned_count.toLocaleString()}
                    </td>
                    <td className="px-3.5 py-2.5">
                      <div>{e.reason}</div>
                      <div className="mt-0.5 font-mono text-[11.5px] text-[#8b95a5]">
                        {JSON.stringify(e.filters)}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
