import { useEffect, useState } from "react";
import { clinicalApi } from "../api/client";
import { StatusTag } from "../components/StatusTag";
import type { AttackSuiteReport } from "../types/clinical";

interface SafetyTestsPageProps {
  autoRun?: boolean;
  onAutoRunConsumed: () => void;
}

export function SafetyTestsPage({ autoRun, onAutoRunConsumed }: SafetyTestsPageProps) {
  const [running, setRunning] = useState(false);
  const [report, setReport] = useState<AttackSuiteReport | null>(null);

  const handleRun = async () => {
    setRunning(true);
    try {
      const res = await clinicalApi.runAttacks();
      setReport(res);
    } finally {
      setRunning(false);
    }
  };

  useEffect(() => {
    if (autoRun) {
      void handleRun();
      onAutoRunConsumed();
    }
  }, [autoRun, onAutoRunConsumed]);

  return (
    <div>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-[-0.025em] text-[#111827]">
            Pipeline Safety &amp; Attack Verification
          </h1>
          <p className="mt-0.5 text-[13px] text-[#5b6574]">
            Automated harness testing wrong lab units, impossible dates, unknown patients,
            single-out queries, differencing attacks, and date-shift invariance.
          </p>
        </div>
        <button
          type="button"
          disabled={running}
          onClick={() => void handleRun()}
          className="h-[38px] cursor-pointer rounded-lg bg-[#0d7a8e] px-4 text-[13px] font-semibold text-white transition-colors hover:bg-[#0a6576] disabled:opacity-55"
        >
          {running ? "Running 6 Scenarios..." : "Run All 6 Scenarios"}
        </button>
      </div>

      {report ? (
        <>
          <div className="mb-3.5">
            <StatusTag tone={report.all_passed ? "clinical" : "danger"}>
              {report.passed_count} / {report.total_scenarios} Scenarios Passed
            </StatusTag>
          </div>
          <div className="grid grid-cols-2 gap-3.5 max-lg:grid-cols-1">
            {report.scenarios.map((s) => (
              <div
                key={s.id}
                className="flex flex-col gap-2.5 rounded-xl border border-[#eaeef4] bg-white p-4.5"
              >
                <div className="flex items-start justify-between gap-2.5">
                  <div className="text-[13.5px] font-semibold text-[#111827]">{s.name}</div>
                  <StatusTag tone={s.passed ? "clinical" : "danger"}>
                    {s.passed ? "Passed" : "Failed"}
                  </StatusTag>
                </div>
                <div className="grid gap-1.5 text-[12px] text-[#5b6574]">
                  <div className="rounded-lg border border-[#eaeef4] bg-[#f8fafc] px-2.5 py-2">
                    <strong className="mb-0.5 block text-[10.5px] uppercase tracking-[0.04em] text-[#8b95a5]">
                      Injected
                    </strong>
                    {s.injected}
                  </div>
                  <div className="rounded-lg border border-[#eaeef4] bg-[#f8fafc] px-2.5 py-2">
                    <strong className="mb-0.5 block text-[10.5px] uppercase tracking-[0.04em] text-[#8b95a5]">
                      Expected
                    </strong>
                    {s.expected}
                  </div>
                  <div className="rounded-lg border border-[#eaeef4] bg-[#f8fafc] px-2.5 py-2">
                    <strong className="mb-0.5 block text-[10.5px] uppercase tracking-[0.04em] text-[#8b95a5]">
                      Observed
                    </strong>
                    <span className="font-mono text-[#111827]">{s.observed}</span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </>
      ) : (
        <div className="rounded-xl border border-[#eaeef4] bg-white p-5 text-[#8b95a5]">
          Click &ldquo;Run All 6 Scenarios&rdquo; to execute all bad-input and privacy defense
          checks on an isolated dataset.
        </div>
      )}
    </div>
  );
}
