/* Generated from schemas/contracts.bundle.json by scripts/gen-types.mjs. Do not edit by hand. */

/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Dimension".
 */
export type Dimension = "demand_pain" | "competition" | "differentiation" | "feasibility" | "risk" | "learning";
export type Reason = string;
export type ClaimId = string;
export type EvidenceIds = string[];
export type Text = string;
export type Claims = Claim[];
export type ClaimId1 = string;
export type MissingIds = string[];
export type Reason1 = string;
export type Supported = boolean;
export type Results = CheckResult[];
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Compute".
 */
export type Compute = "laptop" | "free_gpu" | "paid";
export type Confidence = number;
/**
 * @minItems 1
 */
export type EvidenceIds1 = [string, ...string[]];
export type Model = string;
export type Reason2 = string;
export type RubricVersion = string;
export type Score = number;
export type CardId = string;
export type CardName = string;
export type EvidenceId = string;
export type PublishedAt = string | null;
export type Quote = string;
export type RetrievedAt = string;
/**
 * Retrieval similarity, higher is closer
 */
export type Score1 = number | null;
export type Source = string;
export type Url = string;
/**
 * Which module asked, for traces and budgets
 */
export type Caller = string;
export type Url1 = string;
export type ContentType = string;
export type FetchedAt = string;
export type FromCache = boolean;
export type Status = number;
export type Text1 = string;
export type Url2 = string;
export type Perturbation = string;
export type Score2 = number | null;
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "VerdictLabel".
 */
export type VerdictLabel = "GO" | "PIVOT" | "NO-GO" | "INSUFFICIENT_EVIDENCE";
export type AvailableHours = number;
export type DuplicateEvidenceId = string | null;
export type DuplicateProduct = string | null;
export type EstimatedHours = number;
/**
 * Distinct platforms among those sources
 */
export type NPlatforms = number;
/**
 * Independent sources (distinct cards), see DDR 0001
 */
export type NSources = number;
export type RiskBlockers = string[];
export type Detail = string;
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
export type Customer = string;
export type FetchedAt1 = string;
export type FundingUsd = number | null;
export type Id = string;
export type Name = string;
export type NicheTags = string[];
export type Problem = string;
export type PublishedAt1 = string | null;
/**
 * Platform the card came from, e.g. hackernews, github
 */
export type Source1 = string;
export type Stage = string;
export type Summary = string;
/**
 * Cleaned text used for embeddings
 */
export type Text2 = string;
export type Url3 = string;
export type IdeaId = string;
export type Text3 = string;
export type Title = string;
export type Version = number;
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IdeaSource".
 */
export type IdeaSource = "own" | "generated";
export type CreatedAt = string;
export type IdeaId1 = string;
export type LatestVersion = number;
export type Title1 = string;
/**
 * @maxItems 500
 */
export type Cards = IdeaCard[];
export type Source2 = string;
export type Added = number;
export type Chunks = number;
export type Skipped = number;
export type Updated = number;
export type Content = string;
export type Role = "user" | "assistant";
export type Caller1 = string;
/**
 * When set, the reply must be JSON matching this schema
 */
export type JsonSchema = {
  [k: string]: unknown;
} | null;
export type MaxTokens = number;
/**
 * @minItems 1
 */
export type Messages = [LLMMessage, ...LLMMessage[]];
export type System = string;
export type CostUsd = number;
export type LatencyMs = number;
export type Model1 = string;
export type StopReason = string | null;
export type Text4 = string;
export type TokensIn = number;
export type TokensOut = number;
export type Email = string;
export type Password = string;
export type Compute1 = "laptop" | "free_gpu" | "paid";
export type HoursPerWeek = number;
/**
 * @maxItems 50
 */
export type Interests = string[];
/**
 * @maxItems 50
 */
export type Skills = string[];
export type TeamSize = number;
export type UserId = string;
export type Version1 = number;
export type WeeksAvailable = number;
export type Compute2 = "laptop" | "free_gpu" | "paid";
export type HoursPerWeek1 = number;
/**
 * @maxItems 50
 */
export type Interests1 = string[];
/**
 * @maxItems 50
 */
export type Skills1 = string[];
export type TeamSize1 = number;
export type WeeksAvailable1 = number;
export type Email1 = string;
export type Password1 = string;
export type Input = string;
export type Examples = RubricExample[];
export type Features1 = string[];
export type OutputSchema = string;
export type Scale = string;
export type Version2 = number;
export type CostUsd1 = number;
export type CreatedAt1 = string;
export type CurrentStep = string | null;
export type Error = string | null;
/**
 * Retrieved evidence, for citation links
 */
export type Evidence = EvidenceItem[];
export type IdeaId2 = string | null;
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "RunKind".
 */
export type RunKind = "validate" | "discover";
export type RunId = string;
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "RunStatus".
 */
export type RunStatus = "QUEUED" | "RUNNING" | "WAITING_FOR_ANSWER" | "WAITING_FOR_APPROVAL" | "SUCCEEDED" | "FAILED";
export type StepsDone = string[];
export type UpdatedAt = string;
export type Confidence1 = number | null;
export type IdeaId3 = string;
export type MissingDimensions = Dimension[];
/**
 * Plain-language why, in order
 */
export type Reasons = string[];
export type RunId1 = string;
/**
 * Weighted 0..100; null when a gate decided first
 */
export type Score3 = number | null;
export type Scores = DimensionScore[];
export type Flipped = number;
export type Flips = Flip[];
export type Runs = number;
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Stability".
 */
export type Stability = "STABLE" | "BORDERLINE";
export type TGo = number;
export type TNo = number;
export type Floor = number;
export type Version3 = number;
export type Engine = string;
export type ProfileWeights = string;
export type Prompts = string;
export type Rubrics = string;
export type Change = string;
export type Kind = string;
export type NewValue = number;
export type Changes = WhatIfChange[];
export type NewScore = number | null;
export type WhatWouldMakeGo = WhatIfSuggestion[];
export type Version4 = number | null;
export type Agent = string | null;
export type CostUsd2 = number;
export type RunId2 = string;
export type Seq = number;
export type Step = string | null;
export type Ts = string;
export type Type = string;
export type Evidence1 = EvidenceItem[];
export type RunId3 = string;
export type Abstained = Abstention[];
export type CostUsd3 = number;
export type RubricsVersion = string;
export type Scores1 = DimensionScore[];
export type Agent1 = string;
export type CacheHit = boolean;
export type CostUsd4 = number;
export type Error1 = string | null;
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "TraceKind".
 */
export type TraceKind = "tool_call" | "llm_call" | "decision";
export type LatencyMs1 = number;
export type Model2 = string | null;
export type ParentStep = number | null;
export type Retries = number;
export type RunId4 = string;
export type StepId = number;
export type TokensIn1 = number;
export type TokensOut1 = number;
export type Tool = string | null;
export type Ts1 = string;
/**
 * Model and tool calls made while scoring; M3 writes them to the run trace
 */
export type Trace = TraceRecord[];
export type DateFrom = string | null;
export type DateTo = string | null;
export type Niches = string[];
export type Sources = string[];
export type K = number;
export type Query = string;
export type EmbedModel = string;
export type Items = EvidenceItem[];
export type IdeaId4 = string;
export type RunId5 = string;
export type Version5 = number;
export type AccessToken = string;
export type ExpiresIn = number;
export type TokenType = string;
export type Text5 = string;
export type Title2 = string;
export type IdeaId5 = string;
export type RubricsVersion1 = string;
export type RunId6 = string;
export type Scores2 = DimensionScore[];
export type Version6 = number;
/**
 * Override the goal preset; must add to 100
 */
export type Weights1 = {
  [k: string]: number;
} | null;
/**
 * @minItems 1
 */
export type Changes1 = [WhatIfChange, ...WhatIfChange[]];

export interface IdeaValidatorContracts {}
/**
 * A scorer declined to score a dimension, usually because no evidence supported it.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Abstention".
 */
export interface Abstention {
  dimension: Dimension;
  reason: Reason;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "CheckRequest".
 */
export interface CheckRequest {
  claims: Claims;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Claim".
 */
export interface Claim {
  claim_id: ClaimId;
  evidence_ids?: EvidenceIds;
  text: Text;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "CheckResponse".
 */
export interface CheckResponse {
  results: Results;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "CheckResult".
 */
export interface CheckResult {
  claim_id: ClaimId1;
  missing_ids?: MissingIds;
  reason: Reason1;
  supported: Supported;
}
/**
 * One dimension scored 0..5 by a scorer (Guide §2.2). No evidence ids -> the scorer abstains.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "DimensionScore".
 */
export interface DimensionScore {
  confidence: Confidence;
  dimension: Dimension;
  evidence_ids: EvidenceIds1;
  features?: Features;
  model: Model;
  reason?: Reason2;
  rubric_version: RubricVersion;
  score: Score;
}
export interface Features {
  [k: string]: number | string | null;
}
/**
 * A chunk of a card, returned by M6 search (Guide §2.2). Every claim cites evidence_id.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "EvidenceItem".
 */
export interface EvidenceItem {
  card_id: CardId;
  card_name?: CardName;
  evidence_id: EvidenceId;
  published_at?: PublishedAt;
  quote: Quote;
  retrieved_at: RetrievedAt;
  score?: Score1;
  source: Source;
  url: Url;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "FetchRequest".
 */
export interface FetchRequest {
  caller?: Caller;
  params?: Params;
  url: Url1;
}
export interface Params {
  [k: string]: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "FetchResponse".
 */
export interface FetchResponse {
  content_type: ContentType;
  fetched_at: FetchedAt;
  from_cache: FromCache;
  status: Status;
  text: Text1;
  url: Url2;
}
/**
 * One sensitivity run that changed the verdict.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Flip".
 */
export interface Flip {
  perturbation: Perturbation;
  score: Score2;
  verdict: VerdictLabel;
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
  available_hours: AvailableHours;
  duplicate_evidence_id?: DuplicateEvidenceId;
  duplicate_product?: DuplicateProduct;
  estimated_hours: EstimatedHours;
  n_platforms: NPlatforms;
  n_sources: NSources;
  risk_blockers?: RiskBlockers;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "GateResult".
 */
export interface GateResult {
  detail?: Detail;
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
  customer?: Customer;
  fetched_at: FetchedAt1;
  funding_usd?: FundingUsd;
  id: Id;
  name: Name;
  niche_tags?: NicheTags;
  problem?: Problem;
  published_at?: PublishedAt1;
  source: Source1;
  stage?: Stage;
  summary?: Summary;
  text: Text2;
  url: Url3;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IdeaInput".
 */
export interface IdeaInput {
  idea_id: IdeaId;
  text: Text3;
  title: Title;
  version: Version;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IdeaSummary".
 */
export interface IdeaSummary {
  created_at: CreatedAt;
  idea_id: IdeaId1;
  latest_version: LatestVersion;
  source: IdeaSource;
  title: Title1;
}
/**
 * M6i -> M6: add cards. Idempotent: a URL already stored with the same content is skipped.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IndexRequest".
 */
export interface IndexRequest {
  cards: Cards;
  source: Source2;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "IndexResponse".
 */
export interface IndexResponse {
  added: Added;
  chunks: Chunks;
  skipped: Skipped;
  updated: Updated;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "LLMMessage".
 */
export interface LLMMessage {
  content: Content;
  role: Role;
}
/**
 * Every hosted-model call goes through M5 (the only module with internet access).
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "LLMRequest".
 */
export interface LLMRequest {
  caller?: Caller1;
  json_schema?: JsonSchema;
  max_tokens?: MaxTokens;
  messages: Messages;
  system: System;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "LLMResponse".
 */
export interface LLMResponse {
  cost_usd: CostUsd;
  latency_ms: LatencyMs;
  model: Model1;
  stop_reason?: StopReason;
  text: Text4;
  tokens_in: TokensIn;
  tokens_out: TokensOut;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "LoginRequest".
 */
export interface LoginRequest {
  email: Email;
  password: Password;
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
  hours_per_week: HoursPerWeek;
  interests?: Interests;
  skills?: Skills;
  team_size: TeamSize;
  user_id: UserId;
  version?: Version1;
  weeks_available: WeeksAvailable;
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
  hours_per_week: HoursPerWeek1;
  interests?: Interests1;
  skills?: Skills1;
  team_size: TeamSize1;
  weeks_available: WeeksAvailable1;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "RegisterRequest".
 */
export interface RegisterRequest {
  email: Email1;
  password: Password1;
}
/**
 * A versioned scoring rubric (Guide §10). Loaded from rubrics/<dimension>.yaml.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Rubric".
 */
export interface Rubric {
  anchors: Anchors;
  dimension: Dimension;
  examples?: Examples;
  features?: Features1;
  output_schema?: OutputSchema;
  scale?: Scale;
  version: Version2;
}
export interface Anchors {
  [k: string]: string;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "RubricExample".
 */
export interface RubricExample {
  expected: Expected;
  input: Input;
}
export interface Expected {
  [k: string]: unknown;
}
/**
 * Status of a Discover or Validate run (GET /runs/{id}).
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Run".
 */
export interface Run {
  cost_usd?: CostUsd1;
  created_at: CreatedAt1;
  current_step?: CurrentStep;
  error?: Error;
  evidence?: Evidence;
  idea_id?: IdeaId2;
  kind: RunKind;
  run_id: RunId;
  status: RunStatus;
  steps_done?: StepsDone;
  updated_at: UpdatedAt;
  verdict?: Verdict | null;
  version?: Version4;
}
/**
 * Output of M11 (Guide §2.3). Produced by deterministic code, never by a model.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Verdict".
 */
export interface Verdict {
  confidence: Confidence1;
  gates: Gates;
  idea_id: IdeaId3;
  missing_dimensions?: MissingDimensions;
  reasons?: Reasons;
  run_id: RunId1;
  score: Score3;
  scores: Scores;
  sensitivity: Sensitivity;
  stability: Stability;
  thresholds: Thresholds;
  verdict: VerdictLabel;
  version: Version3;
  versions: Versions;
  weakest_dimension?: Dimension | null;
  weights: Weights;
  what_would_make_go?: WhatWouldMakeGo;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Sensitivity".
 */
export interface Sensitivity {
  flipped: Flipped;
  flips?: Flips;
  runs: Runs;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Thresholds".
 */
export interface Thresholds {
  T_go?: TGo;
  T_no?: TNo;
  floor?: Floor;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "Versions".
 */
export interface Versions {
  engine: Engine;
  profile_weights?: ProfileWeights;
  prompts?: Prompts;
  rubrics?: Rubrics;
}
export interface Weights {
  [k: string]: number;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "WhatIfSuggestion".
 */
export interface WhatIfSuggestion {
  change: Change;
  changes: Changes;
  new_score: NewScore;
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
  kind: Kind;
  new_value: NewValue;
}
/**
 * Live progress event (SSE in Phase 2). Phase 1 stores them; the UI polls GET /runs/{id}.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "RunEvent".
 */
export interface RunEvent {
  agent?: Agent;
  cost_usd?: CostUsd2;
  data?: Data;
  run_id: RunId2;
  seq: Seq;
  step?: Step;
  ts: Ts;
  type: Type;
}
export interface Data {
  [k: string]: unknown;
}
/**
 * M3 -> M9: score one idea version for one student.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ScoreRequest".
 */
export interface ScoreRequest {
  evidence: Evidence1;
  idea: IdeaInput;
  profile: Profile;
  run_id: RunId3;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ScoreResponse".
 */
export interface ScoreResponse {
  abstained?: Abstained;
  cost_usd?: CostUsd3;
  gate_inputs: GateInputs;
  rubrics_version?: RubricsVersion;
  scores: Scores1;
  trace?: Trace;
}
/**
 * One line in traces/<run_id>.jsonl (Guide §2.3). Full input/output so runs can be replayed.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "TraceRecord".
 */
export interface TraceRecord {
  agent: Agent1;
  cache_hit?: CacheHit;
  cost_usd?: CostUsd4;
  error?: Error1;
  input?: Input1;
  kind: TraceKind;
  latency_ms?: LatencyMs1;
  model?: Model2;
  output?: Output;
  parent_step?: ParentStep;
  retries?: Retries;
  run_id: RunId4;
  step_id: StepId;
  tokens_in?: TokensIn1;
  tokens_out?: TokensOut1;
  tool?: Tool;
  ts: Ts1;
}
export interface Input1 {
  [k: string]: unknown;
}
export interface Output {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "SearchFilters".
 */
export interface SearchFilters {
  date_from?: DateFrom;
  date_to?: DateTo;
  niches?: Niches;
  sources?: Sources;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "SearchRequest".
 */
export interface SearchRequest {
  filters?: SearchFilters;
  k?: K;
  query: Query;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "SearchResponse".
 */
export interface SearchResponse {
  embed_model: EmbedModel;
  items: Items;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "StartRunResponse".
 */
export interface StartRunResponse {
  idea_id: IdeaId4;
  run_id: RunId5;
  version: Version5;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "TokenResponse".
 */
export interface TokenResponse {
  access_token: AccessToken;
  expires_in: ExpiresIn;
  token_type?: TokenType;
}
/**
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "ValidateRequest".
 */
export interface ValidateRequest {
  text: Text5;
  title: Title2;
}
/**
 * M3 -> M11 POST /verdict.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "VerdictRequest".
 */
export interface VerdictRequest {
  gate_inputs: GateInputs;
  goal: Goal;
  idea_id: IdeaId5;
  rubrics_version?: RubricsVersion1;
  run_id: RunId6;
  scores: Scores2;
  version: Version6;
  weights?: Weights1;
}
/**
 * M11 POST /whatif: recompute a verdict with hypothetical changes applied.
 *
 * This interface was referenced by `IdeaValidatorContracts`'s JSON-Schema
 * via the `definition` "WhatIfRequest".
 */
export interface WhatIfRequest {
  changes: Changes1;
  request: VerdictRequest;
}
