export type StageStatus = "pending" | "running" | "waiting" | "completed" | "failed" | "skipped";
export type RunStatus =
  | "created"
  | "queued"
  | "running"
  | "awaiting_clarification"
  | "awaiting_approval"
  | "completed"
  | "failed";

export interface Stage {
  key: string;
  label: string;
  status: StageStatus;
  message: string | null;
  started_at: string | null;
  finished_at: string | null;
  progress: { done: number; total: number; label?: string } | null;
}

export interface RunEvent {
  t: string;
  stage: string;
  msg: string;
}

export interface Run {
  id: string;
  brief: string;
  status: RunStatus;
  current_stage: string | null;
  source: "user" | "demo";
  agent_name: string | null;
  options: Record<string, unknown>;
  stages: Stage[];
  events: RunEvent[];
  metrics: Record<string, any>;
  error: string | null;
  created_at: string | null;
  updated_at: string | null;
  active?: boolean;
}

export interface Dashboard {
  total_runs: number;
  agents_generated: number;
  failed_runs: number;
  in_progress: number;
  evaluation_runs: number;
  average_quality: number | null;
  total_iterations: number;
  recent: Run[];
}

export interface ClarifyingQuestion {
  question: string;
  why: string;
  suggested_answer: string;
}

export interface IntakeAnalysis {
  agent_name: string;
  purpose: string;
  audience: string;
  tone: string;
  requested_capabilities: string[];
  missing_information: string[];
  questions: ClarifyingQuestion[];
}

export interface Clarification {
  question: string;
  answer: string;
  why: string;
  answered_by: "requester" | "default";
}

export interface Requirements {
  agent_name: string;
  purpose: string;
  brief: string;
  scope: string;
  target_audience: string;
  tone: string;
  requested_capabilities: string[];
  supported_topics: string[];
  must_answer_topics: string[];
  must_refuse_topics: string[];
  document_coverage: { document: string; doc_type: string; summary: string; topics: string[] }[];
  unsupported_requirements: string[];
  partially_supported_requirements: string[];
  clarifications: Clarification[];
  assumptions: string[];
  acceptance_criteria: string[];
  approved: boolean;
  approved_by: string | null;
}

export interface GroundabilityItem {
  requirement: string;
  kind: "capability" | "topic";
  status: "supported" | "partial" | "unsupported";
  rationale: string;
  evidence: { source: string; chunk_id: string; quote: string; score: number }[];
  verified_quotes: number;
  unverified_quotes: number;
  satisfied_by_tool: string | null;
  recommendation: string;
  status_overridden: string | null;
}

export interface GroundabilityReport {
  items: GroundabilityItem[];
  supported: number;
  partial: number;
  unsupported: number;
  injection_warnings: Record<string, string[]>;
  blocking: boolean;
  summary: string;
}

export interface RequirementsBundle {
  status: RunStatus;
  brief: string;
  intake_analysis: IntakeAnalysis | null;
  requirements: Requirements | null;
  requirements_md: string | null;
  groundability: GroundabilityReport | null;
}

export interface ToolBinding {
  name: string;
  reason: string;
  config: Record<string, unknown>;
}

export interface AgentDefinition {
  agent_id: string;
  version: number;
  name: string;
  description: string;
  target_audience: string;
  tone: string;
  scope: string;
  limitations: string[];
  in_scope_topics: string[];
  out_of_scope_topics: string[];
  prompt_sections: Record<string, string>;
  system_prompt: string;
  chunking: { strategy: string; chunk_size: number; chunk_overlap: number; csv_rows_per_chunk: number };
  embedding: { provider: string; model: string };
  retrieval: {
    top_k: number;
    min_score: number;
    hybrid_alpha: number;
    query_expansion: boolean;
    max_context_chars: number;
  };
  tools: ToolBinding[];
  rejected_tools: { name: string; reason: string }[];
  output_contract: { format: string; fields: Record<string, string>; rules: string[] };
  refusal_message: string;
  documents: string[];
  generator_model: string;
  created_at: string;
}

export interface EvalCase {
  id: string;
  category: "answerable" | "out_of_scope" | "edge";
  subcategory: string;
  question: string;
  expected_facts: string[];
  expected_sources: string[];
  expected_evidence: string[];
  expected_behavior: "answer" | "refuse" | "clarify_or_answer";
  difficulty: string;
  generation_meta: Record<string, any>;
}

export interface Citation {
  source: string;
  chunk_id: string;
  valid: boolean;
}

export interface RetrievedRef {
  chunk_id: string;
  source: string;
  score: number;
  text: string;
}

export interface ToolCall {
  name: string;
  arguments: Record<string, unknown>;
  ok: boolean;
  result: unknown;
  error: string | null;
}

export interface AgentResponse {
  answer: string;
  citations: Citation[];
  refused: boolean;
  refusal_reason: string | null;
  confidence: number | null;
  tool_calls: ToolCall[];
  retrieved: RetrievedRef[];
  contract_valid: boolean;
  warnings: string[];
  latency_seconds: number;
}

export interface CaseResult {
  case_id: string;
  category: string;
  subcategory: string;
  question: string;
  expected_behavior: string;
  response: AgentResponse;
  checks: Record<string, any>;
  scores: Record<string, number>;
  passed: boolean;
  failure_category: string | null;
  failure_reason: string | null;
}

export interface Metrics {
  total: number;
  passed: number;
  failed: number;
  overall_score: number;
  groundedness: number | null;
  correctness: number | null;
  citation_accuracy: number | null;
  refusal_accuracy: number | null;
  relevance: number | null;
  completeness: number | null;
  by_category: Record<string, { total: number; passed: number; pass_rate: number }>;
  failure_categories: Record<string, number>;
  avg_latency_seconds: number | null;
}

export interface EvalRun {
  iteration: number;
  definition_version: number;
  results: CaseResult[];
  metrics: Metrics;
}

export interface EvaluationsBundle {
  dataset: { cases: EvalCase[]; distribution: Record<string, number>; generation_report: Record<string, any> } | null;
  results: {
    final_iteration: number | null;
    final_definition_version?: number;
    final_metrics: Metrics | null;
    judge_bias_controls?: Record<string, any>;
    runs: EvalRun[];
  };
}

export interface Change {
  target: string;
  category: string;
  before: unknown;
  after: unknown;
  reason: string;
  addressed_cases: string[];
  rejection_reason: string | null;
}

export interface IterationLog {
  iteration: number;
  definition_version_before: number;
  definition_version_after: number;
  previous_score: number;
  new_score: number | null;
  delta: number | null;
  failed_case_ids: string[];
  failure_categories: Record<string, number>;
  root_causes: string[];
  changes: Change[];
  outcome: "improved" | "regressed" | "unchanged" | "not_run";
  kept: boolean;
  newly_passing: string[];
  newly_failing: string[];
  note: string;
}

export interface ScorecardRow {
  iteration: number;
  version: number;
  score: number;
  kept: boolean;
  metrics: Partial<Metrics>;
}

export interface AgentSummary {
  agent_id: string;
  name: string;
  description: string;
  version: number;
  tools: string[];
  documents: string[];
  status: RunStatus;
  source: string;
  final_score: number | null;
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
  response?: AgentResponse;
  error?: string;
}
