/* Generated from schemas/contracts.bundle.json by scripts/gen-types.mjs. Do not edit by hand. */

/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Dimension".
 */
export type Dimension = "demand_pain" | "competition" | "differentiation" | "feasibility" | "risk" | "learning";
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IdeaSource".
 */
export type IdeaSource = "own" | "generated";
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Compute".
 */
export type Compute = "laptop" | "free_gpu" | "paid";
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Stability".
 */
export type Stability = "STABLE" | "BORDERLINE";
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "VerdictLabel".
 */
export type VerdictLabel = "GO" | "PIVOT" | "NO-GO" | "INSUFFICIENT_EVIDENCE";
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "GateStatus".
 */
export type GateStatus = "pass" | "fail" | "not_checked";
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Goal".
 */
export type Goal = "startup" | "portfolio" | "course_project";
export type Compute1 = "laptop" | "free_gpu" | "paid";
export type Compute2 = "laptop" | "free_gpu" | "paid";
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "RunKind".
 */
export type RunKind = "validate" | "discover";
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "RunStatus".
 */
export type RunStatus = "QUEUED" | "RUNNING" | "WAITING_FOR_ANSWER" | "WAITING_FOR_APPROVAL" | "SUCCEEDED" | "FAILED";
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "TraceKind".
 */
export type TraceKind = "tool_call" | "llm_call" | "decision";

export interface IdeaValidatorContracts {}
/**
 * A scorer declined to score a dimension, usually because no evidence supported it.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Abstention".
 */
export interface Abstention {
  dimension: Dimension;
  reason: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "AnswerItem".
 */
export interface AnswerItem {
  question_id: string;
  value: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "AnswerRequest".
 */
export interface AnswerRequest {
  /**
   * @minItems 1
   */
  answers: [AnswerItem, ...AnswerItem[]];
}
/**
 * An expensive step waiting for the student's yes or no (U4).
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Approval".
 */
export interface Approval {
  budget_tokens: number;
  description: string;
  estimated_tokens: number;
  step: string;
  tokens_used: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ApproveRequest".
 */
export interface ApproveRequest {
  approve: boolean;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Budget".
 */
export interface Budget {
  budget_tokens: number;
  max_steps: number;
  pages_budget?: number;
  steps?: number;
  tokens_used?: number;
}
/**
 * U8: press "Challenge" on one dimension's claim of a version's verdict.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ChallengeClaimRequest".
 */
export interface ChallengeClaimRequest {
  dimension: string;
  version: number;
}
/**
 * M12 POST /challenge: keep only objections backed by real evidence.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ChallengeRequest".
 */
export interface ChallengeRequest {
  evidence: EvidenceItem[];
  idea: IdeaInput;
  objections: Objection[];
  run_id?: string;
}
/**
 * A chunk of a card, returned by M6 search (Guide §2.2). Every claim cites evidence_id.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "EvidenceItem".
 */
export interface EvidenceItem {
  card_id: string;
  card_name?: string;
  evidence_id: string;
  published_at?: string | null;
  quote: string;
  /**
   * Score the results were ordered by (RRF or reranker)
   */
  rank_score?: number | null;
  retrieved_at: string;
  /**
   * Cosine similarity to the query (0..1), whatever the search mode
   */
  score?: number | null;
  source: string;
  url: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IdeaInput".
 */
export interface IdeaInput {
  idea_id: string;
  text: string;
  title: string;
  version: number;
}
/**
 * An argument against an idea on one dimension, which must cite evidence (from the Skeptic,
 * or from a student pressing "Challenge").
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Objection".
 */
export interface Objection {
  dimension: Dimension;
  evidence_ids?: string[];
  objection_id: string;
  text: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ChallengeResponse".
 */
export interface ChallengeResponse {
  accepted: Objection[];
  model?: string;
  verdicts: ObjectionVerdict[];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ObjectionVerdict".
 */
export interface ObjectionVerdict {
  accepted: boolean;
  objection_id: string;
  reason: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "CheckRequest".
 */
export interface CheckRequest {
  claims: Claim[];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Claim".
 */
export interface Claim {
  claim_id: string;
  evidence_ids?: string[];
  text: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "CheckResponse".
 */
export interface CheckResponse {
  results: CheckResult[];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "CheckResult".
 */
export interface CheckResult {
  claim_id: string;
  missing_ids?: string[];
  reason: string;
  supported: boolean;
}
/**
 * U8: the student presses "Challenge" on a score's claim. The critic re-checks it.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ClaimChallengeRequest".
 */
export interface ClaimChallengeRequest {
  evidence: EvidenceItem[];
  run_id?: string;
  score: DimensionScore;
}
/**
 * One dimension scored 0..5 by a scorer (Guide §2.2). No evidence ids -> the scorer abstains.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "DimensionScore".
 */
export interface DimensionScore {
  confidence: number;
  dimension: Dimension;
  /**
   * @minItems 1
   */
  evidence_ids: [string, ...string[]];
  features?: {
    [k: string]: number | string | null;
  };
  model: string;
  reason?: string;
  rubric_version: string;
  score: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ClaimChallengeResponse".
 */
export interface ClaimChallengeResponse {
  dimension: Dimension;
  outcome: "defended" | "removed";
  reason: string;
  supporting_ids?: string[];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "CompareResponse".
 */
export interface CompareResponse {
  a: IdeaDetail;
  a_verdict: string | null;
  b: IdeaDetail;
  b_verdict: string | null;
  rows: CompareRow[];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IdeaDetail".
 */
export interface IdeaDetail {
  idea_id: string;
  source: IdeaSource;
  title: string;
  versions: VersionSummary[];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "VersionSummary".
 */
export interface VersionSummary {
  confidence: number | null;
  created_at: string;
  run_id: string | null;
  score: number | null;
  stability: string | null;
  status: string | null;
  text: string;
  verdict: string | null;
  version: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "CompareRow".
 */
export interface CompareRow {
  a: number | null;
  b: number | null;
  dimension: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "DebateRound".
 */
export interface DebateRound {
  /**
   * title -> accepted objections
   */
  defeated?: {
    [k: string]: string[];
  };
  proposed: string[];
  round: number;
  survived?: string[];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "DiscoverIdea".
 */
export interface DiscoverIdea {
  gap_evidence_ids?: string[];
  idea_id: string;
  niche?: string | null;
  rank: number;
  reason: string;
  score: number | null;
  stability: Stability;
  text: string;
  title: string;
  verdict: VerdictLabel;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "DiscoverRequest".
 */
export interface DiscoverRequest {
  n?: number;
  /**
   * A niche or topic, or empty for any
   */
  wish?: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "DiscoverResult".
 */
export interface DiscoverResult {
  ideas: DiscoverIdea[];
  niches?: string[];
  rounds: DebateRound[];
}
/**
 * M6 POST /embed: the embedding model lives only in M6; other services ask it for vectors.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "EmbedRequest".
 */
export interface EmbedRequest {
  kind?: "query" | "passage";
  /**
   * @minItems 1
   * @maxItems 64
   */
  texts: [string, ...string[]];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "EmbedResponse".
 */
export interface EmbedResponse {
  embed_model: string;
  vectors: number[][];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "FetchRequest".
 */
export interface FetchRequest {
  /**
   * Max pages this run may fetch
   */
  budget_pages?: number | null;
  /**
   * Which module asked, for traces and budgets
   */
  caller?: string;
  /**
   * POST body (e.g. a GraphQL query)
   */
  json_body?: {
    [k: string]: unknown;
  } | null;
  method?: "GET" | "POST";
  params?: {
    [k: string]: string;
  };
  /**
   * Counts this fetch against the run's page budget
   */
  run_id?: string | null;
  url: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "FetchResponse".
 */
export interface FetchResponse {
  content_type: string;
  fetched_at: string;
  from_cache: boolean;
  /**
   * Instruction-like passages stripped by the sanitiser
   */
  injections_removed?: number;
  status: number;
  text: string;
  url: string;
}
/**
 * One sensitivity run that changed the verdict.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Flip".
 */
export interface Flip {
  perturbation: string;
  score: number | null;
  verdict: VerdictLabel;
}
/**
 * A niche where people describe a problem more often than products address it.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Gap".
 */
export interface Gap {
  demand: number;
  description: string;
  /**
   * @minItems 1
   */
  evidence_ids: [string, ...string[]];
  id: string;
  niche_id: string;
  niche_name: string;
  score: number;
  supply: number;
  title: string;
}
/**
 * Numbers M11's hard gates need besides the six scores (Description §5.2).
 *
 * Computed in code by M9 from the evidence and the profile, never by a model.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "GateInputs".
 */
export interface GateInputs {
  available_hours: number;
  duplicate_evidence_id?: string | null;
  duplicate_product?: string | null;
  estimated_hours: number;
  /**
   * Distinct platforms among those sources
   */
  n_platforms: number;
  /**
   * Independent sources (distinct cards), see DDR 0001
   */
  n_sources: number;
  risk_blockers?: string[];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "GateResult".
 */
export interface GateResult {
  detail?: string;
  status: GateStatus;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Gates".
 */
export interface Gates {
  duplicate: GateResult;
  evidence: GateResult;
  feasibility: GateResult;
  risk: GateResult;
}
/**
 * A product, startup or idea found in a public source (Guide §2.1). Stored by M6.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IdeaCard".
 */
export interface IdeaCard {
  customer?: string;
  fetched_at: string;
  funding_usd?: number | null;
  id: string;
  name: string;
  niche_tags?: string[];
  problem?: string;
  published_at?: string | null;
  /**
   * Platform the card came from, e.g. hackernews, github
   */
  source: string;
  stage?: string;
  summary?: string;
  /**
   * Cleaned text used for embeddings
   */
  text: string;
  url: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IdeaProposal".
 */
export interface IdeaProposal {
  /**
   * Added by the Gap Analyst
   */
  complaints?: string[];
  /**
   * Every idea cites its gap evidence
   *
   * @minItems 1
   */
  gap_evidence_ids: [string, ...string[]];
  /**
   * Added by the Gap Analyst
   */
  missing_features?: string[];
  niche_id?: string | null;
  proposal_id: string;
  round?: number;
  text: string;
  title: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IdeaSummary".
 */
export interface IdeaSummary {
  created_at: string;
  idea_id: string;
  latest_version: number;
  source: IdeaSource;
  title: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IdeateRequest".
 */
export interface IdeateRequest {
  evidence?: EvidenceItem[];
  gaps?: Gap[];
  n?: number;
  niches?: NicheMatch[];
  profile: Profile;
  /**
   * Ideas the Skeptic defeated last round
   */
  rejected?: IdeaProposal[];
  rejected_reasons?: string[];
  round?: number;
  run_id?: string;
  /**
   * Niche the student asked for, if any
   */
  wish?: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "NicheMatch".
 */
export interface NicheMatch {
  niche: Niche;
  similarity: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Niche".
 */
export interface Niche {
  /**
   * Problem and question posts (demand signals)
   */
  demand: number;
  description?: string;
  /**
   * Card ids
   */
  example_cards?: string[];
  id: string;
  keywords?: string[];
  label_source?: "llm" | "keywords";
  months?: NicheMonth[];
  name: string;
  /**
   * Cards in the niche
   */
  size: number;
  status: "rising" | "flat" | "saturated";
  /**
   * Launched products / repositories (competition)
   */
  supply: number;
  /**
   * Relative monthly growth of the niche's share of launches
   */
  trend_slope: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "NicheMonth".
 */
export interface NicheMonth {
  /**
   * Products launched in this niche that month (supply)
   */
  launches: number;
  /**
   * Problem posts / questions in this niche that month (demand)
   */
  mentions: number;
  month: string;
  /**
   * Niche launches / all launches that month
   */
  share: number;
}
/**
 * Stored profile (Guide §2.1). `version` increases on every update and is part of cache keys.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Profile".
 */
export interface Profile {
  compute?: Compute1;
  goal: Goal;
  hours_per_week: number;
  /**
   * @maxItems 50
   */
  interests?: string[];
  /**
   * @maxItems 50
   */
  skills?: string[];
  team_size: number;
  user_id: string;
  version?: number;
  weeks_available: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IdeateResponse".
 */
export interface IdeateResponse {
  ideas: IdeaProposal[];
  model?: string;
}
/**
 * M6i -> M6: add cards. Idempotent: a URL already stored with the same content is skipped.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IndexRequest".
 */
export interface IndexRequest {
  /**
   * @maxItems 500
   */
  cards: IdeaCard[];
  source: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IndexResponse".
 */
export interface IndexResponse {
  added: number;
  chunks: number;
  skipped: number;
  updated: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "LLMMessage".
 */
export interface LLMMessage {
  content: string;
  role: "user" | "assistant";
}
/**
 * Every hosted-model call goes through M5 (the only module with internet access).
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "LLMRequest".
 */
export interface LLMRequest {
  /**
   * Max tokens this run may use
   */
  budget_tokens?: number | null;
  caller?: string;
  /**
   * When set, the reply must be JSON matching this schema
   */
  json_schema?: {
    [k: string]: unknown;
  } | null;
  max_tokens?: number;
  /**
   * @minItems 1
   */
  messages: [LLMMessage, ...LLMMessage[]];
  /**
   * Override the default model (e.g. a cheaper one)
   */
  model?: string | null;
  /**
   * Counts tokens against the run's budget
   */
  run_id?: string | null;
  system: string;
  temperature?: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "LLMResponse".
 */
export interface LLMResponse {
  cache_hit?: boolean;
  cost_usd: number;
  latency_ms: number;
  model: string;
  provider?: string;
  stop_reason?: string | null;
  text: string;
  tokens_in: number;
  tokens_out: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "LoginRequest".
 */
export interface LoginRequest {
  email: string;
  password: string;
}
/**
 * M9 -> M10 POST /score: one dimension, in the prompt format the fine-tuned model was trained on.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ModelScoreRequest".
 */
export interface ModelScoreRequest {
  dimension: Dimension;
  /**
   * Ids the reply may cite
   */
  evidence_ids: string[];
  rubric_ref: string;
  run_id?: string;
  system: string;
  user: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ModelScoreResponse".
 */
export interface ModelScoreResponse {
  attempts?: number;
  confidence: number;
  evidence_ids: string[];
  /**
   * True when M10 fell back to the hosted model
   */
  fallback_used?: boolean;
  latency_ms?: number;
  model: string;
  reason: string;
  score: number;
  tokens_in?: number;
  tokens_out?: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "NicheMatchRequest".
 */
export interface NicheMatchRequest {
  k?: number;
  text: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "NicheMatchResponse".
 */
export interface NicheMatchResponse {
  build_id?: string | null;
  matches: NicheMatch[];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Pending".
 */
export interface Pending {
  approval?: Approval | null;
  kind: "question" | "approval";
  questions?: Question[];
}
/**
 * Asked only when the answer could change the result (here: the feasibility gate flips).
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Question".
 */
export interface Question {
  /**
   * @minItems 2
   */
  options: [QuestionOption, QuestionOption, ...QuestionOption[]];
  question_id: string;
  reason: string;
  text: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "QuestionOption".
 */
export interface QuestionOption {
  /**
   * Added to the idea text when chosen
   */
  append_text: string;
  estimated_hours: number;
  feasibility_pass: boolean;
  label: string;
  value: string;
}
/**
 * What the student edits (PUT /profile).
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ProfileIn".
 */
export interface ProfileIn {
  compute?: Compute2;
  goal: Goal;
  hours_per_week: number;
  /**
   * @maxItems 50
   */
  interests?: string[];
  /**
   * @maxItems 50
   */
  skills?: string[];
  team_size: number;
  weeks_available: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "RailRequest".
 */
export interface RailRequest {
  text: string;
}
/**
 * Input rail for student text: instruction-like text is rejected before any agent sees it.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "RailResponse".
 */
export interface RailResponse {
  allowed: boolean;
  reasons?: string[];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "RegisterRequest".
 */
export interface RegisterRequest {
  email: string;
  password: string;
}
/**
 * A versioned scoring rubric (Guide §10). Loaded from rubrics/<dimension>.yaml.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Rubric".
 */
export interface Rubric {
  anchors: {
    [k: string]: string;
  };
  dimension: Dimension;
  examples?: RubricExample[];
  features?: string[];
  output_schema?: string;
  scale?: string;
  version: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "RubricExample".
 */
export interface RubricExample {
  expected: {
    [k: string]: unknown;
  };
  input: string;
}
/**
 * Status of a Discover or Validate run (GET /runs/{id}).
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Run".
 */
export interface Run {
  budget?: Budget | null;
  /**
   * The verdict came from the cache (same inputs and versions)
   */
  cache_hit?: boolean;
  /**
   * Steps reused from the step cache
   */
  cached_steps?: string[];
  cost_usd?: number;
  created_at: string;
  current_step?: string | null;
  discover?: DiscoverResult | null;
  error?: string | null;
  /**
   * Retrieved evidence, for citation links
   */
  evidence?: EvidenceItem[];
  idea_id?: string | null;
  kind: RunKind;
  /**
   * Objections the critic accepted
   */
  objections?: Objection[];
  pending?: Pending | null;
  run_id: string;
  status: RunStatus;
  steps_done?: string[];
  updated_at: string;
  verdict?: Verdict | null;
  version?: number | null;
}
/**
 * Output of M11 (Guide §2.3). Produced by deterministic code, never by a model.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Verdict".
 */
export interface Verdict {
  confidence: number | null;
  gates: Gates;
  idea_id: string;
  missing_dimensions?: Dimension[];
  /**
   * Score points removed per dimension by accepted objections
   */
  penalties?: {
    [k: string]: number;
  };
  /**
   * Plain-language why, in order
   */
  reasons?: string[];
  run_id: string;
  /**
   * Weighted 0..100; null when a gate decided first
   */
  score: number | null;
  scores: DimensionScore[];
  sensitivity: Sensitivity;
  stability: Stability;
  thresholds: Thresholds;
  verdict: VerdictLabel;
  version: number;
  versions: Versions;
  weakest_dimension?: Dimension | null;
  weights: {
    [k: string]: number;
  };
  what_would_make_go?: WhatIfSuggestion[];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Sensitivity".
 */
export interface Sensitivity {
  flipped: number;
  flips?: Flip[];
  runs: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Thresholds".
 */
export interface Thresholds {
  T_go?: number;
  T_no?: number;
  floor?: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Versions".
 */
export interface Versions {
  engine: string;
  profile_weights?: string;
  prompts?: string;
  rubrics?: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "WhatIfSuggestion".
 */
export interface WhatIfSuggestion {
  change: string;
  changes: WhatIfChange[];
  new_score: number | null;
  new_stability: Stability;
  new_verdict: VerdictLabel;
}
/**
 * A hypothetical change. `kind` is "score" (a dimension moves) or "hours" (more build hours).
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "WhatIfChange".
 */
export interface WhatIfChange {
  dimension?: Dimension | null;
  kind: string;
  new_value: number;
}
/**
 * Live progress event, streamed to the UI over SSE (GET /runs/{id}/events).
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "RunEvent".
 */
export interface RunEvent {
  agent?: string | null;
  cost_usd?: number;
  data?: {
    [k: string]: unknown;
  };
  run_id: string;
  seq: number;
  step?: string | null;
  ts: string;
  type: string;
}
/**
 * M3 -> M9: score one idea version for one student.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ScoreRequest".
 */
export interface ScoreRequest {
  /**
   * Token budget left for this run
   */
  budget_tokens?: number | null;
  evidence: EvidenceItem[];
  idea: IdeaInput;
  /**
   * Nearest niche from M7, for trend features
   */
  niche?: NicheMatch | null;
  profile: Profile;
  run_id: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ScoreResponse".
 */
export interface ScoreResponse {
  abstained?: Abstention[];
  cost_usd?: number;
  /**
   * Scorers that should have used a model but fell back to the heuristic (timeout, model error, rate limit). M3 does not cache such results, so the next run tries the model again.
   */
  fallback_scorers?: string[];
  gate_inputs: GateInputs;
  prompts_version?: string;
  rubrics_version?: string;
  scores: DimensionScore[];
  /**
   * Model and tool calls made while scoring; M3 writes them to the run trace
   */
  trace?: TraceRecord[];
}
/**
 * One line in traces/<run_id>.jsonl (Guide §2.3). Full input/output so runs can be replayed.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "TraceRecord".
 */
export interface TraceRecord {
  agent: string;
  cache_hit?: boolean;
  cost_usd?: number;
  error?: string | null;
  input?: {
    [k: string]: unknown;
  };
  kind: TraceKind;
  latency_ms?: number;
  model?: string | null;
  output?: {
    [k: string]: unknown;
  };
  parent_step?: number | null;
  retries?: number;
  run_id: string;
  step_id: number;
  tokens_in?: number;
  tokens_out?: number;
  tool?: string | null;
  ts: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "SearchFilters".
 */
export interface SearchFilters {
  date_from?: string | null;
  date_to?: string | null;
  niches?: string[];
  sources?: string[];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "SearchRequest".
 */
export interface SearchRequest {
  filters?: SearchFilters;
  k?: number;
  /**
   * vector only, keyword only, both merged with RRF, or RRF then cross-encoder rerank
   */
  mode?: "vector" | "keyword" | "hybrid" | "hybrid_rerank";
  query: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "SearchResponse".
 */
export interface SearchResponse {
  embed_model: string;
  items: EvidenceItem[];
  mode?: string;
  reranker?: string | null;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "SkepticRequest".
 */
export interface SkepticRequest {
  evidence: EvidenceItem[];
  idea: IdeaInput;
  max_objections?: number;
  run_id?: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "SkepticResponse".
 */
export interface SkepticResponse {
  model?: string;
  objections: Objection[];
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "StartRunResponse".
 */
export interface StartRunResponse {
  idea_id: string;
  run_id: string;
  version: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "TokenResponse".
 */
export interface TokenResponse {
  access_token: string;
  expires_in: number;
  token_type?: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ValidateRequest".
 */
export interface ValidateRequest {
  text: string;
  title: string;
}
/**
 * M3 -> M11 POST /verdict.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "VerdictRequest".
 */
export interface VerdictRequest {
  /**
   * Objections the critic accepted; M11 applies the §5.3 penalties
   */
  accepted_objections?: Objection[];
  gate_inputs: GateInputs;
  goal: Goal;
  idea_id: string;
  prompts_version?: string;
  rubrics_version?: string;
  run_id: string;
  scores: DimensionScore[];
  version: number;
  /**
   * Override the goal preset; must add to 100
   */
  weights?: {
    [k: string]: number;
  } | null;
}
/**
 * U7: apply one "what would make this GO" suggestion -> a new version, re-scored.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "WhatIfApplyRequest".
 */
export interface WhatIfApplyRequest {
  /**
   * How the student will make the change
   */
  note?: string;
  /**
   * Index into the verdict's what_would_make_go
   */
  suggestion?: number;
  version: number;
}
/**
 * M11 POST /whatif: recompute a verdict with hypothetical changes applied.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "WhatIfRequest".
 */
export interface WhatIfRequest {
  /**
   * @minItems 1
   */
  changes: [WhatIfChange, ...WhatIfChange[]];
  request: VerdictRequest;
}
