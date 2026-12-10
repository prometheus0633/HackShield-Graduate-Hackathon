// Types mirror the backend's JSON exactly (snake_case, null fields omitted).
// Every optional field here is one the backend can leave out.

export type SourceType = 'form' | 'image' | 'pdf' | 'audio' | 'contract';
export type Decision = 'covered' | 'not_covered' | 'undetermined';
export type Route = 'automatic' | 'human_review' | 'fraud_review';
export type FraudRisk = 'low' | 'medium' | 'high' | 'unknown';
export type ConsistencyStatus = 'consistent' | 'ambiguous' | 'inconsistent';

export interface Evidence {
  evidence_id: string;
  source_type: SourceType;
  source_ref?: string;
  claim: string;
  confidence: number;
  attributes?: Record<string, unknown>;
}

export interface FraudSignalDetail {
  signal_id: string;
  label: string;
  weight: number;
  evidence_refs?: string[];
  rationale?: string;
}

export interface FraudAssessment {
  score: number;
  signals: string[];
  signal_details?: FraudSignalDetail[];
  risk?: FraudRisk;
  assessable?: boolean;
}

export interface ConsistencyReport {
  status: ConsistencyStatus;
  issues: string[];
  material_contradiction?: boolean;
}

export interface EvidenceStore {
  claim_id: string;
  domain: string;
  evidences: Evidence[];
  fraud: FraudAssessment;
  consistency: ConsistencyReport;
}

export interface ClauseFinding {
  clause_id: string;
  title: string;
  retrieval_score: number;
  applicable: boolean;
  reason?: string;
  supporting_evidence?: string[];
  snippet?: string;
}

export interface TraceStep {
  step: string;
  status: string;
  duration_ms: number;
  attempts?: number;
  detail?: string;
  produced_evidence?: string[];
}

export interface ProcessingTrace {
  claim_id: string;
  steps: TraceStep[];
  total_duration_ms: number;
  llm_used: boolean;
  damage_analyzer?: string;
  schema_violations: number;
  regenerations: number;
  estimated_cost_eur: number;
}

export interface ClaimDecision {
  claim_id: string;
  decision: Decision;
  route: Route;
  fraud_score: number;
  fraud_risk: FraudRisk;
  fraud_signals?: string[];
  eligible_amount_eur?: number;
  deductible_applied_eur?: number;
  citations: string[];
  confidence: number;
  needs_human_review: boolean;
  explanation?: string;
  error_states?: string[];
  clause_findings?: ClauseFinding[];
  letter_draft?: string;
  trace?: ProcessingTrace;
}

export interface Attachment {
  type?: string;
  path?: string;
  supported?: boolean;
}

export interface Incident {
  date?: string;
  type?: string;
  description?: string;
  location?: string;
  estimated_amount_eur?: number;
}

export interface InlinePolicy {
  policy_id?: string;
  coverage?: string;
  deductible_eur?: number;
}

export interface ClaimSubmission {
  claim_id?: string;
  domain?: string;
  policy_id?: string;
  declared_at?: string;
  incident?: Incident;
  estimated_amount_eur?: number;
  attachments?: (Attachment | string)[];
  reported_by?: string;
  policy?: InlinePolicy;
}

export interface IntakeReport {
  accepted: boolean;
  errors: string[];
  warnings: string[];
  resolved_attachments?: Attachment[];
  missing_attachments?: string[];
  unsupported_attachments?: string[];
}

export interface ProcessedClaim {
  claim_id: string;
  submission?: ClaimSubmission;
  intake: IntakeReport;
  evidence_store: EvidenceStore;
  decision: ClaimDecision;
  schema_validation?: { valid: boolean; violations: string[] };
  citation_check?: { valid: boolean; unknown: string[]; unsupported: string[]; checked: number };
}

export interface ClaimSummary {
  claim_id: string;
  decision: Decision;
  route: Route;
  fraud_score: number;
  fraud_risk: FraudRisk;
  eligible_amount_eur?: number;
  confidence: number;
  needs_human_review: boolean;
  evidence_count: number;
  citation_count: number;
  error_states?: string[];
  latency_ms: number;
}

export interface HumanReview {
  claim_id: string;
  human_decision: Decision;
  approved_amount_eur?: number;
  reviewer?: string;
  rationale?: string;
  reviewed_at?: string;
  machine_decision: Decision;
  agrees_with_machine: boolean;
}

export interface AgreementReport {
  reviewed: number;
  agreements: number;
  agreement_rate: number;
  total_claims: number;
}

export interface MetricsSnapshot {
  claims_processed: number;
  avg_latency_ms: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  max_latency_ms: number;
  decisions: Record<string, number>;
  routes: Record<string, number>;
  human_review_rate: number;
  automatic_rate: number;
  agent_invocations: Record<string, number>;
  agent_failures: Record<string, number>;
  agent_failure_rate: Record<string, number>;
  schema_violations: number;
  regenerations: number;
  citations_checked: number;
  citations_unresolved: number;
  citations_unsupported: number;
  citation_validity_rate: number;
  citation_support_rate: number;
  decisions_without_valid_citation: number;
  estimated_cost_eur: number;
  estimated_cost_per_claim_eur: number;
  damage_analyzer?: string;
  llm_enabled: boolean;
}

export interface CaseOutcome {
  claim_id: string;
  expected_decision: string;
  actual_decision: string;
  decision_matches: boolean;
  expected_route: string;
  actual_route: string;
  route_matches: boolean;
  /** Absent when the expectation leaves it unscored. */
  expected_fraud_risk?: string;
  actual_fraud_risk: string;
  fraud_risk_matches: boolean;
  required_citations: string[];
  actual_citations: string[];
  missing_required_citations: string[];
  citations_satisfied: boolean;
  all_citations_resolve: boolean;
  fraud_score: number;
  fraud_signals: string[];
  eligible_amount_eur?: number;
  expected_eligible_amount_eur?: number;
  eligible_amount_matches: boolean;
  confidence: number;
  error_states: string[];
  latency_ms: number;
  estimated_cost_eur: number;
  evidence_count: number;
  consistency_status: string;
}

export interface EvaluationReport {
  run_at: string;
  configuration: string;
  case_count: number;
  decision_accuracy: number;
  route_accuracy: number;
  fraud_risk_accuracy: number;
  fully_correct_rate: number;
  required_citation_coverage: number;
  citation_resolution_rate: number;
  decisions_without_valid_citation: number;
  human_review_rate: number;
  automatic_rate: number;
  route_distribution: Record<string, number>;
  decision_distribution: Record<string, number>;
  fraud_confusion_matrix: {
    true_positives: number;
    false_positives: number;
    true_negatives: number;
    false_negatives: number;
  };
  fraud_precision: number;
  fraud_recall: number;
  fraud_f1: number;
  fraud_score_by_case: Record<string, number>;
  avg_latency_ms: number;
  p95_latency_ms: number;
  estimated_cost_per_claim_eur: number;
  cases: CaseOutcome[];
  holdout?: DatasetScore;
  sensitivity?: SensitivityResult;
}

export interface DatasetScore {
  dataset: string;
  description: string;
  case_count: number;
  decision_accuracy: number;
  route_accuracy: number;
  fraud_risk_accuracy: number;
  eligible_amount_accuracy: number;
  fully_correct_rate: number;
  required_citation_coverage: number;
  citation_resolution_rate: number;
  fraud_precision: number;
  fraud_recall: number;
  fraud_f1: number;
  misses: string[];
  cases: CaseOutcome[];
}

export interface SensitivityResult {
  method: string;
  cases_per_run: number;
  runs: number;
  perturbations_with_changes: number;
  perturbations: { parameter: string; baseline: number; tested: number; changed_cases: string[] }[];
  margins: { claim_id: string; fraud_score: number; nearest_threshold: number; margin: number }[];
}

export interface FraudRuleDescription {
  id: string;
  weight: number;
  description: string;
}

export interface Clause {
  clause_id: string;
  title: string;
  text: string;
}

export interface SystemDescription {
  agents: string[];
  damage_analyzer: string;
  llm_enabled: boolean;
  evidence_store_schema: string;
  contract_source: string;
  fraud_rules: string[];
}

export interface Policy {
  policy_id: string;
  product?: string;
  effective_from?: string;
  effective_to?: string;
  coverage: string[];
  deductible_eur?: number;
}

export interface ExpectedResult {
  claim_id: string;
  coverage_decision: string;
  route: string;
  fraud_risk: string;
  required_citations: string[];
}

export interface SyntheticCase {
  claim: ClaimSubmission;
  expected?: ExpectedResult;
}

export interface AttachmentOption {
  path: string;
  file_name: string;
  modality: SourceType;
}
