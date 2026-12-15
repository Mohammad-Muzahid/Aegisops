// Shapes returned by the AegisOps API (backend/src/aegisops/domain and api/v1).
export type Severity = "low" | "medium" | "high" | "critical";
export type IncidentStatus =
  | "open" | "investigating" | "awaiting_approval" | "executing" | "validating" | "resolved" | "failed" | "cancelled";
export type StatementKind = "fact" | "observation" | "inference" | "hypothesis" | "recommendation";

export interface Incident {
  id: string; title: string; description: string; severity: Severity; status: IncidentStatus;
  affected_services: string[]; created_by: string; created_at: string; updated_at: string;
  resolved_at: string | null; root_cause: string | null; confidence: number | null;
}
export interface IncidentEvent { id: number; type: string; message: string; actor: string; at: string; data: Record<string, unknown> }
export interface Approval {
  id: string; incident_id: string; action: string; permission: string; risk: string; reason: string;
  rollback: string | null; status: "pending" | "approved" | "rejected" | "expired"; requested_by: string;
  requested_at: string; decided_by: string | null; decided_at: string | null; decision_note: string | null;
  params: { steps?: RemediationStep[]; tools?: string[] };
}
export interface AuditEntry { id: number; actor: string; actor_kind: string; action: string; target: string | null; details: Record<string, unknown>; at: string }
export interface Page<T> { items: T[]; total: number; limit: number; offset: number }
export interface Evidence { id: string; source: string; tool: string; summary: string; live: boolean; signals: string[]; data: Record<string, unknown>; at: string }
export interface Finding { agent: string; kind: StatementKind; statement: string; confidence: number; evidence_ids: string[] }
export interface Candidate { cause: string; explanation: string; confidence: number; kind: StatementKind; supporting_evidence: string[]; contradicting_evidence: string[] }
export interface RemediationStep { action: string; target: string; description: string; permission: string; params: Record<string, unknown> }
export interface RemediationPlan { steps: RemediationStep[]; rollback: string; validation: string[]; risk: string; rationale: string }
export interface InvestigationState {
  incident_id: string; classification: string | null; plan: string[]; evidence: Evidence[]; agent_findings: Finding[];
  root_cause_candidates: Candidate[]; confidence: number; remediation_plan: RemediationPlan | null;
  approval_status: string | null; approval_id: string | null; execution_result: Record<string, unknown> | null;
  validation_result: { passed?: boolean; remaining?: Record<string, string[]>; checked?: string[] } | null;
  report: Report | null; iterations: number; tool_calls: number;
}
export interface Report {
  outcome: string; status: IncidentStatus; summary: string; recommendations: string[];
  root_cause: { cause: string; confidence: number; kind: StatementKind; explanation: string } | null;
  timeline: { at: string; actor: string; action: string; detail: string }[];
  llm: Usage; note: string | null;
}
export interface Usage { calls: number; errors: number; tokens_in: number; tokens_out: number; cost_usd: number; cost_complete: boolean; models: string[] }
export interface AgentRun { agent: string; status: string; tokens_in?: number; tokens_out?: number; cost_usd?: number; latency_ms?: number; model?: string; tool_calls?: number; error?: string }
export interface Investigation {
  status: "queued" | "running" | "awaiting_approval" | "finished" | "error";
  progress: Record<string, { status: string; at: string }>; report: Report | null; state: InvestigationState;
  usage: Usage; agent_runs?: AgentRun[]; tool_calls?: { agent: string; tool: string; ok?: boolean; ms?: number; error?: string; permission?: string }[];
  error?: string;
}
export interface Summary {
  incidents_total: number; incidents_active: number; critical_active: number; approvals_pending: number;
  by_status: Record<string, number>; by_severity: Record<string, number>; recent: Incident[];
}
export type AutomationUnit = "seconds" | "minutes" | "hours" | "days";
export interface Automation {
  enabled: boolean; every: number; unit: AutomationUnit; last_run_at: string | null; next_run_at: string | null;
  last_result: { checked: number; opened: string[]; error: string | null; problems: { service: string; what: string; incident_id: string; note: string }[] } | null;
}
export interface AiConnection { id: string; name: string; kind: "free" | "subscription" | "key"; models: string[]; ready: boolean; detail: string; can_connect: boolean }
export interface AiModel { current: { connection: string; model: string }; saved: boolean; connections: AiConnection[] }
