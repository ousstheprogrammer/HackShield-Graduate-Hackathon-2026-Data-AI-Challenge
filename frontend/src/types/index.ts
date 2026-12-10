export type Json = Record<string, any>;

export interface ClaimRow {
  claim_id: string;
  status: string;
  metadata: Json;
  created_at: string;
  updated_at: string;
  decision: string | null;
  route: string | null;
  fraud_score: number | null;
  fraud_level: string | null;
}

export interface Evidence {
  evidence_id: string;
  source_type: string;
  source_ref?: string;
  claim: string;
  confidence: number;
  attributes?: Json;
}

export interface Decision {
  claim_id: string;
  decision: "covered" | "not_covered" | "human_review";
  route: "automatic" | "human_review" | "fraud_review";
  fraud_score: number;
  fraud_level: string;
  fraud_signals: string[];
  eligible_amount_eur: number | null;
  citations: string[];
  confidence: number;
  needs_human_review: boolean;
  explanation: string;
  error_state: string | null;
  missing_information: string[];
  contradictions: string[];
  relevant_clauses: { clause_id: string; title: string; evidence_id: string; why: string }[];
  limitations: string[];
  decision_trace: { step: number; rule: string; result: string; detail: string; evidence: string[] }[];
  config_version: string;
  timestamp: string;
  disclaimer: string;
  letter?: string;
  timings_ms?: Record<string, number>;
}

export interface EvidenceStore {
  claim_id: string;
  evidences: Evidence[];
  fraud: { score: number; signals: string[]; level?: string; indicators?: { name: string; weight: number; severity: string; description: string; evidence: string[] }[] };
  consistency: { status: string; issues: string[]; checks?: { code: string; state: string; explanation: string; evidence: string[] }[] };
}

export interface AuditEvent { ts: string; component: string; version: string; event: string; payload: Json; hash: string }
export interface Stats {
  total: number; processed: number; requiring_review: number; covered: number; not_covered: number; fraud_review: number;
  high_risk: number; avg_processing_ms: number | null; fraud_level_distribution: Record<string, number>; by_status: Record<string, number>;
}
