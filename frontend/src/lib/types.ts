/** Shared TypeScript types mirroring the FastAPI backend contracts. */

export type FieldType = "integer" | "real" | "boolean" | "date";
export type ComparisonOp = "<" | "<=" | ">" | ">=" | "==" | "!=";
export type LogicalOp = "AND" | "OR" | "NOT";
export type ScalarValue = number | boolean | string;
export type LanguageCode = "en" | "si" | "ta";
export type TabId = "verify" | "simulator" | "multilingual" | "reports";
export type SolverStatus = "sat" | "unsat" | "unknown" | "not_run";
export type EquivalenceStatus =
  | "EQUIVALENT"
  | "NOT_EQUIVALENT"
  | "INVALID"
  | "UNKNOWN";

export interface FieldDomain {
  min: number | null;
  max: number | null;
  min_inclusive: boolean;
  max_inclusive: boolean;
}

export interface FieldDefinition {
  name: string;
  type: FieldType;
  unit: string | null;
  description: string | null;
  domain: FieldDomain | null;
}

export interface AtomicCondition {
  kind: "atomic";
  field: string;
  op: ComparisonOp;
  value: ScalarValue;
  description?: string | null;
}

export interface LogicalCondition {
  kind: "logical";
  op: LogicalOp;
  operands: Condition[];
}

export type Condition = AtomicCondition | LogicalCondition;

export interface RuleSet {
  fields: Record<string, FieldDefinition>;
  rules: Condition[];
  exceptions: Condition[];
}

export interface PolicyVersion {
  version_id: string;
  label: string;
  description?: string | null;
  source_document?: string | null;
  is_synthetic?: boolean;
  rule_set: RuleSet;
  metadata?: Record<string, unknown>;
}

export type Profile = Record<string, ScalarValue>;

export interface Counterexample {
  direction: "A_ONLY" | "B_ONLY";
  witness: Profile;
  explanation: string;
}

export interface VerificationResult {
  version_a: string;
  version_b: string;
  status: EquivalenceStatus;
  equivalent: boolean;
  a_not_b_solver: SolverStatus;
  b_not_a_solver: SolverStatus;
  counterexamples: Counterexample[];
  missing_in_b: string[];
  extra_in_b: string[];
  missing_rules_in_b: string[];
  extra_rules_in_b: string[];
  notes: string[];
}

export interface FlipProfile {
  profile: Profile;
  reference_eligible: boolean;
  version_eligible: boolean;
}

export interface SimulationResult {
  total_profiles: number;
  reference_version: string;
  version_order: string[];
  eligible_counts: Record<string, number>;
  flipped_counts: Record<string, number>;
  flipped_profiles: Record<string, FlipProfile[]>;
  any_flip_profile_count: number;
}

export interface DemoDataset {
  experiment_id: string | null;
  title: string | null;
  policy: {
    name?: string;
    issuer?: string;
    source_document?: string;
    source_language?: string;
  };
  metadata: Record<string, string>;
  versions: Record<string, PolicyVersion>;
  simulation_grid: Record<string, ScalarValue[]>;
  profile_count: number;
  verification: Record<string, VerificationResult>;
  simulation: SimulationResult;
  disclaimer: string;
}

export interface ProviderStatus {
  gemini: boolean;
  openai_compat: boolean;
  openai_compat_model: string | null;
  default_provider: string;
}

export interface HealthStatus {
  status: string;
  service: string;
  api_version: string;
  z3_version: string;
  gemini_configured: boolean;
  gemini_model: string;
  providers?: ProviderStatus;
  bge_m3_available: boolean;
  persistence: string;
}

export type ExtractionProvider = "auto" | "gemini" | "openai_compat";

export interface PageSegment {
  page: number;
  text: string;
}

export interface DocumentPayload {
  source_name: string;
  content_type: "pdf" | "text";
  language: string | null;
  encoding: string | null;
  page_count: number;
  total_chars: number;
  text: string;
  pages: PageSegment[];
  clauses: string[];
}

export interface ClauseEvidence {
  field: string;
  op: string;
  value: ScalarValue;
  source_quote: string;
  language: string;
  confidence: number | null;
  extraction_notes: string | null;
}

export interface ExtractionResult {
  version: PolicyVersion;
  evidence: ClauseEvidence[];
  notes: string[];
  language: string;
  model: string;
  extraction_method: string;
  provider_used?: string;
  model_used?: string;
  fallback_reason?: string | null;
}

export interface CanonicalField {
  name: string;
  type: FieldType;
  unit?: string | null;
  description?: string | null;
}

export interface ExtractRequest {
  text: string;
  language: LanguageCode;
  version_label: string;
  version_id?: string;
  canonical_fields?: CanonicalField[];
  provider?: ExtractionProvider;
}

export interface PolicyClause {
  scope?: string;
  text: string;
  rule_ir?: Record<string, unknown> | null;
  note?: string | null;
}

export interface RealPolicyBenchmark {
  version_id: string;
  label: string;
  source_type: string;
  change?: string;
  note?: string;
}

export interface RealPolicyDocument {
  id: string;
  title: string;
  short_title: string;
  institution: string;
  source_type: string;
  source_url: string;
  document_date: string;
  application_deadline?: string | null;
  language: string;
  text_source?: string;
  summary: string;
  clauses: PolicyClause[];
  notes?: string[];
  sample_text: string;
  controlled_mutation_benchmarks?: RealPolicyBenchmark[];
}

export interface PolicyCatalog {
  catalog_version: string;
  title?: string;
  description?: string;
  disclaimer?: string;
  source_types?: Record<string, string>;
  count?: number;
  documents: RealPolicyDocument[];
}

export interface VerifyRequest {
  version_a: PolicyVersion;
  version_b: PolicyVersion;
  simulation_profiles?: Profile[];
}

export interface VerifyResponse {
  verification: VerificationResult;
  simulation: SimulationResult | null;
  disclaimer: string;
}

export interface SimulateRequest {
  versions: Record<string, PolicyVersion>;
  profiles: Profile[];
  reference?: string;
}

export interface SimulateResponse {
  simulation: SimulationResult;
  disclaimer: string;
}

export interface VerifyAndSaveRequest extends VerifyRequest {
  title?: string;
}

export interface AuditReport {
  report_id: string;
  created_at: string;
  title: string | null;
  version_a: PolicyVersion;
  version_b: PolicyVersion;
  verification: VerificationResult;
  simulation: SimulationResult | null;
  disclaimer: string;
  source: string;
}

export interface SaveReportResponse {
  report_id: string;
  report: AuditReport;
}

export interface ReportSummary {
  report_id: string;
  created_at: string;
  title: string | null;
  version_a: string;
  version_b: string;
  status: EquivalenceStatus;
  equivalent: boolean;
  has_simulation: boolean;
}

export interface ReportsListResponse {
  count: number;
  reports: ReportSummary[];
  disclaimer: string;
}

export interface CustomPair {
  versionA: PolicyVersion;
  versionB: PolicyVersion;
  revision: number;
}

export interface Clause {
  clause_id: string;
  text: string;
  language?: string;
  field?: string | null;
  semantic_key?: string | null;
}

export interface AlignmentMatch {
  source_clause: Clause;
  target_clause: Clause;
  score: number;
  method: string;
  aligned: boolean;
}

export interface AlignmentResult {
  method_used: string;
  bge_m3_available: boolean;
  encoder_name: string | null;
  matches: AlignmentMatch[];
  unmatched_source: Clause[];
  unmatched_target: Clause[];
  notes: string[];
}

export interface AlignRequest {
  source_clauses: Clause[];
  target_clauses: Clause[];
}
