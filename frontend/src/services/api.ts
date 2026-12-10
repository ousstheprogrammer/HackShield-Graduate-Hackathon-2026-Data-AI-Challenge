import type { AuditEvent, ClaimRow, Decision, EvidenceStore, Json, Stats } from "../types";

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  if (!r.ok) {
    let detail: any = r.statusText;
    try { detail = (await r.json()).detail ?? detail; } catch { /* not JSON */ }
    throw Object.assign(new Error(typeof detail === "string" ? detail : detail.reason ?? JSON.stringify(detail)), { detail, status: r.status });
  }
  return r.json() as Promise<T>;
}
const post = <T,>(url: string, body?: unknown) =>
  req<T>(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });

export const api = {
  stats: () => req<Stats>("/api/stats"),
  claims: () => req<ClaimRow[]>("/api/claims"),
  claim: (id: string) => req<ClaimRow & { documents: Json[]; reviews: Json[] }>(`/api/claims/${id}`),
  create: (body: Json) => post<ClaimRow>("/api/claims", body),
  upload: (id: string, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return req<Json>(`/api/claims/${id}/documents`, { method: "POST", body: fd });
  },
  analyze: (id: string) => post<Json>(`/api/claims/${id}/analyze`),
  results: (id: string) => req<{ evidence_store: EvidenceStore; decision: Decision }>(`/api/claims/${id}/results`),
  audit: (id: string) => req<{ chain_valid: boolean; events: AuditEvent[] }>(`/api/claims/${id}/audit`),
  review: (id: string, body: Json) => post<Json>(`/api/claims/${id}/review`, body),
  loadDemo: () => post<Json[]>("/api/demo/load"),
  docUrl: (id: string, name: string) => `/api/claims/${id}/documents/${encodeURIComponent(name)}`,
};
