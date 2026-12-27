import { useCallback, useEffect, useState } from "react";
import { clinicalApi } from "./api/client";
import { Sidebar } from "./components/Sidebar";
import { Topbar } from "./components/Topbar";
import { AuditTrailPage } from "./pages/AuditTrailPage";
import { CohortQueryPage } from "./pages/CohortQueryPage";
import { DataReportsPage, type ReportTab } from "./pages/DataReportsPage";
import { OverviewPage } from "./pages/OverviewPage";
import { SafetyTestsPage } from "./pages/SafetyTestsPage";
import type {
  AuditEvent,
  CatalogResponse,
  HealthResponse,
  NormalizationMetric,
  RejectionsResponse,
  ResearchQuestionResponse,
  ViewId,
} from "./types/clinical";

export function App() {
  const [activeView, setActiveView] = useState<ViewId>("overview");
  const [reportTab, setReportTab] = useState<ReportTab>("rules");
  const [queryPreset, setQueryPreset] = useState<"research" | "diff" | null>(null);
  const [autoRunAttacks, setAutoRunAttacks] = useState(false);

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [rq, setRq] = useState<ResearchQuestionResponse | null>(null);
  const [metrics, setMetrics] = useState<NormalizationMetric[]>([]);
  const [rejections, setRejections] = useState<RejectionsResponse | null>(null);
  const [catalog, setCatalog] = useState<CatalogResponse | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [error, setError] = useState<string | null>(null);

  const refreshAudit = useCallback(async () => {
    try {
      const res = await clinicalApi.auditLog(50);
      setAuditEvents(res.events);
    } catch {
      // Ignore transient poll errors
    }
  }, []);

  useEffect(() => {
    let mounted = true;
    Promise.all([
      clinicalApi.health(),
      clinicalApi.researchQuestion(),
      clinicalApi.metrics(),
      clinicalApi.rejections(50),
      clinicalApi.catalog(),
      clinicalApi.auditLog(50),
    ])
      .then(([h, r, m, rej, cat, aud]) => {
        if (!mounted) return;
        setHealth(h);
        setRq(r);
        setMetrics(m.metrics);
        setRejections(rej);
        setCatalog(cat);
        setAuditEvents(aud.events);
      })
      .catch((err: Error) => {
        if (!mounted) return;
        setError(err.message);
      });
    return () => {
      mounted = false;
    };
  }, []);

  const handleNavigate = (
    view: ViewId,
    opts?: {
      reportTab?: ReportTab;
      preset?: "research" | "diff";
      autoRunAttacks?: boolean;
    }
  ) => {
    if (opts?.reportTab) setReportTab(opts.reportTab);
    if (opts?.preset) setQueryPreset(opts.preset);
    if (opts?.autoRunAttacks) setAutoRunAttacks(true);
    setActiveView(view);
    if (view === "audit") void refreshAudit();
    window.scrollTo({ top: 0, behavior: "instant" });
  };

  return (
    <div className="flex min-h-screen max-md:flex-col">
      <Sidebar
        activeView={activeView}
        auditCount={auditEvents.length}
        onSelect={(v) => handleNavigate(v)}
      />

      <div className="clinical-backdrop ml-[212px] flex min-w-0 flex-1 flex-col max-md:ml-0">
        <Topbar activeView={activeView} kThreshold={health?.k_anonymity_threshold ?? 10} />

        <main className="w-full max-w-[1240px] px-8 pt-6.5 pb-14 max-md:px-4">
          {error && (
            <div className="rounded-xl border border-[#efcaca] bg-[#fdf2f2] p-4 text-[13px] text-[#b94a48]">
              Failed to load clinical API: {error}
            </div>
          )}

          {!error && (!health || !rq) && (
            <div className="rounded-xl border border-[#eaeef4] bg-white p-6 text-[13px] text-[#8b95a5]">
              Loading de-identified clinical store...
            </div>
          )}

          {health && rq && activeView === "overview" && (
            <OverviewPage health={health} rq={rq} onNavigate={handleNavigate} />
          )}

          {activeView === "query" && (
            <CohortQueryPage
              catalog={catalog}
              initialPreset={queryPreset}
              onPresetConsumed={() => setQueryPreset(null)}
              onAuditChanged={() => void refreshAudit()}
            />
          )}

          {activeView === "attacks" && (
            <SafetyTestsPage
              autoRun={autoRunAttacks}
              onAutoRunConsumed={() => setAutoRunAttacks(false)}
            />
          )}

          {health && activeView === "reports" && (
            <DataReportsPage
              health={health}
              metrics={metrics}
              rejections={rejections}
              initialTab={reportTab}
            />
          )}

          {activeView === "audit" && (
            <AuditTrailPage events={auditEvents} onRefresh={() => void refreshAudit()} />
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
