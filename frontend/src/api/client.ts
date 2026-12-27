import type {
  AttackSuiteReport,
  AuditEvent,
  CatalogResponse,
  CohortQueryRequest,
  CohortQueryResponse,
  HealthResponse,
  NormalizationMetric,
  RejectionsResponse,
  ResearchQuestionResponse,
} from "../types/clinical";

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`Request failed (${res.status}): ${url}`);
  }
  return res.json() as Promise<T>;
}

export const clinicalApi = {
  health: () => getJson<HealthResponse>("/api/health"),
  researchQuestion: () => getJson<ResearchQuestionResponse>("/api/research-question"),
  metrics: () => getJson<{ metrics: NormalizationMetric[] }>("/api/metrics"),
  rejections: (limit = 50) => getJson<RejectionsResponse>(`/api/rejections?limit=${limit}`),
  catalog: () => getJson<CatalogResponse>("/api/catalog"),
  auditLog: (limit = 50) => getJson<{ events: AuditEvent[] }>(`/api/audit-log?limit=${limit}`),

  async queryCohort(
    payload: CohortQueryRequest
  ): Promise<{ status: number; data: CohortQueryResponse }> {
    const res = await fetch("/api/query/cohort", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = (await res.json()) as CohortQueryResponse;
    return { status: res.status, data };
  },

  async resetSession(sessionId: string): Promise<void> {
    await fetch(`/api/session/${encodeURIComponent(sessionId)}/reset`, {
      method: "POST",
    });
  },

  async runAttacks(): Promise<AttackSuiteReport> {
    const res = await fetch("/api/demo/run-attacks", { method: "POST" });
    if (!res.ok) {
      throw new Error(`Attack suite failed (${res.status})`);
    }
    return res.json() as Promise<AttackSuiteReport>;
  },
};
