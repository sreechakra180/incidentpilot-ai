export type Status = "healthy" | "degraded" | "down" | "critical" | string;
export type Severity = "critical" | "high" | "medium" | "low";

export interface MetricPoint {
  timestamp: string; is_simulated: boolean; anomaly: boolean;
  cpu: number | null; memory: number | null; disk: number | null; network: number | null;
  latency_ms: number | null; error_rate: number | null; db_connections: number | null;
}
export interface ServiceRow {
  id: number; name: string; display_name: string; kind: string; status: Status; is_simulated: boolean;
  version: string; replicas: number; dependencies: string[]; open_incidents: number;
  data_source: string; latest_metrics: Partial<MetricPoint> | null; model: { trained: boolean; source: string | null };
}
export interface StageEntry { stage: string; agent: string; message: string; at: string }
export interface Incident {
  id: number; key: string; title: string; description: string; severity: Severity; status: string; category: string;
  service: string; detected_at: string; resolved_at: string | null; investigation_progress: number;
  current_stage: string; stage_log?: StageEntry[]; is_simulated: boolean;
}
export interface Evidence {
  id: number; classification: "confirmed_evidence" | "hypothesis" | "external_documentation" | "recommended_action";
  kind: string; source: string; title: string; content: string; data: Record<string, unknown>; observed_at: string | null;
}
export interface Hypothesis {
  id: string; title: string; description: string; component: string; confidence: number;
  confidence_label: "high" | "medium" | "low"; supporting_evidence_ids: number[]; missing_signals: string[];
  research_query: string; target_service: string; reasoning?: string;
  external_support?: { supports: number; inconclusive: number; does_not_support: number };
}
export interface Correlation { hypothesis_id: string; source_url: string; verdict: "supports" | "does_not_support" | "inconclusive"; matched_terms: string[]; explanation: string }
export interface Report {
  id: number; summary: string; root_cause: string | null; confidence: number; hypotheses: Hypothesis[];
  correlations: Correlation[]; security_findings: { type: string; title: string; severity: string; detail: string; source: string | null }[];
  llm_used: boolean; llm_model: string | null; notes: string[]; created_at: string;
}
export interface Approval { approver: string; decision: string; comment: string; created_at: string }
export interface Action {
  id: number; incident_id: number; incident_key?: string; action_type: string; target_service: string;
  parameters: Record<string, unknown>; title: string; reason: string; potential_impact: string;
  risk_level: "low" | "medium" | "high"; rank: number; status: string; requires_approval: boolean;
  result: Record<string, unknown> | null; executed_at: string | null; approvals: Approval[]; created_at: string;
}
export interface Verification {
  id: number; incident_id: number; incident_key?: string; recovered: boolean;
  checks: { check: string; before: number | null; after: number | null; passed: boolean; limit?: number; detail?: string }[]; action_id: number | null;
  before_metrics: Record<string, Record<string, number>>;
  after_metrics: Record<string, Record<string, number>>; anomaly_rate_before: number | null; anomaly_rate_after: number | null;
  service_status: string; details: string; created_at: string;
}
export interface Research {
  id: number; incident_id: number | null; operation: string; query: string; olostep_id: string | null; status: string;
  urls: (string | { url: string; title?: string; credibility?: string })[]; summary: string; content_excerpt: string;
  error: string | null; latency_ms: number | null; credits_consumed: number | null; created_at: string;
  data: Record<string, unknown>;
}
export interface PhysicalAnomaly {
  id: number; asset_id: number; asset_key?: string; asset?: string; incident_id: number | null; timestamp: string;
  metric: string; observed: number; expected_min: number | null; expected_max: number | null; severity: string;
  score: number; detector: string; is_simulated: boolean;
}
export interface Mission {
  id: number; incident_id: number | null; asset: string | null; environment_uuid: string | null;
  robot_twin_uuid: string | null; camera_twin_uuid: string | null; channel: string; mode: string;
  instruction: string; distance_m: number; plan: Record<string, unknown>; status: string; approval_status: string;
  approved_by: string | null; approved_at: string | null; external_ref: string | null;
  history: { event: string; at: string; [k: string]: unknown }[]; error: string | null; created_at: string;
  inspection?: { displacement_m: number | null; motion_verified: boolean; camera_available: boolean; summary: string } | null;
}
export interface InspectionEvidence {
  id: number; kind: string; observation_type: string; title: string; content: string; has_file: boolean;
  frame_url: string | null; captured_at: string | null; created_at: string; data: Record<string, unknown>;
}
export interface IncidentDetail extends Incident {
  anomalies: { id: number; service: string; timestamp: string; score: number; category: string;
    contributing_features: Record<string, number>; detector: string }[];
  evidence: Evidence[]; report: Report | null; report_count: number; research: Research[]; actions: Action[];
  verifications: Verification[]; physical_anomalies: PhysicalAnomaly[]; inspection_missions: Mission[];
}
