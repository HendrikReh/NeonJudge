export interface BoardDict {
  points: number[];
  you: Record<string, number>;
  opp: Record<string, number>;
  you_bar: number;
  opp_bar: number;
  you_off: number;
  opp_off: number;
  you_pips: number;
  opp_pips: number;
  pip_diff: number;
  is_contact: boolean;
}

export interface MoveStep {
  from: number;
  to: number;
  hit: boolean;
}

export interface CandidateMove {
  rank: number;
  move: string;
  equity: number | null;
  diff: number | null;
  win_pct: number | null;
  gammon_pct: number | null;
  bg_pct: number | null;
  resulting_board?: BoardDict | null;
  steps?: MoveStep[];
}

export interface PositionData {
  id: number;
  match_id: number;
  game_num: number;
  move_num: number;
  player_name: string;
  xgid: string;
  board: BoardDict;
  dice: string;
  match_length: number;
  away_player: number;
  away_opp: number;
  crawford: boolean;
  cube_value: number;
  cube_owner: number;
  recorded_move: string;
  best_move: string | null;
  equity_loss: number | null;
  top_equity_gap: number | null;
  legal_move_count: number;
  candidates: CandidateMove[];
  analysis_source: string;
}

export interface MatchSummary {
  id: number;
  filename: string;
  format: string;
  player_a: string;
  player_b: string;
  match_length: number;
  imported_at: string;
  position_count: number;
}

/** POST /api/matches/import: the match plus the .xg records that could not be read, counted by type. */
export interface ImportedMatchSummary extends Omit<MatchSummary, 'imported_at'> {
  skipped_records: Record<string, number>;
}

export interface GoldConcept {
  id: string;
  text: string;
  core: boolean;
}

export type ItemFraming = 'single_best' | 'contrast';
export type DatasetSplit = 'train' | 'dev' | 'test';
export type Severity = 'blocker' | 'tolerable';
export type RevealPolicy = 'per_position' | 'strict_blind';

export interface BenchmarkItemData {
  id: number;
  benchmark_id: number;
  position_id: number;
  framing_mode: ItemFraming;
  dataset_split: DatasetSplit;
  target_move: string;
  contrast_move: string | null;
  archetype_tags: string[];
  gold_checklist: GoldConcept[];
  expert_reference_note: string;
  position: PositionData;
}

export interface BenchmarkSummary {
  id: number;
  name: string;
  description: string;
  created_at: string;
  item_count: number;
  run_count: number;
  session_count: number;
  failure_mode_count: number;
}

export interface FailureModeData {
  id: number;
  code: string;
  name: string;
  definition: string;
  severity: Severity;
  count?: number;
}

export interface CodeCheckItem {
  id: string;
  name: string;
  passed: boolean;
  details: string;
  offending_tokens?: unknown[];
}

export interface CodeEvalResult {
  passed: boolean;
  failed_count: number;
  checks: CodeCheckItem[];
}

export interface InlineAnnotationData {
  id: number;
  start_offset: number;
  end_offset: number;
  selected_text: string;
  category: string;
  comment: string;
}

/** A move token in a response with its code-check verdict (offsets are JavaScript string indices). */
export interface MoveSpan {
  start: number;
  end: number;
  type: 'move' | 'illegal';
  from: number;
  to: number;
  hit: boolean;
  label: string;
  reason: string;
}

/** Blind move selection: the play on the response's MOVE: line, scored by engine equity loss. */
export interface MoveChoice {
  chosen: string | null;
  status: 'best' | 'listed' | 'unlisted' | 'unscored' | 'illegal' | 'missing';
  matched_move: string | null;
  rank: number | null;
  equity_loss: number | null;
  lower_bound: boolean;
  blunder: boolean | null;
}

export interface ResponseReviewData {
  review_id: number;
  response_id: number | null; // null until revealed (groups responses by run)
  benchmark_item_id: number;
  blind_alias: string;
  revealed: boolean;
  response_text: string;
  thinking_trace: string | null;
  rendered_prompt_text: string | null; // null until revealed (shows prompt mode / board format)
  rendered_image_url: string | null;
  code_eval_passed: boolean;
  code_eval: CodeEvalResult;
  move_spans: MoveSpan[];
  move_choice: MoveChoice | null; // choose_move runs only
  error_message: string | null;
  verdict: 'pass' | 'fail' | null;
  open_coding_note: string;
  non_model_issue: boolean;
  failure_mode_ids: number[];
  checked_concepts: string[];
  rank_order: number | null;
  reviewed_at: string | null;
  annotations: InlineAnnotationData[];
  model_provider: string | null;
  model_id: string | null;
  prompt_mode: string | null;
  board_rep: string | null;
  framing_mode: string | null;
  latency_ms: number | null;
  tokens_per_sec: number | null;
  cost_usd: number | null;
}

export interface ReviewSessionItemBlock {
  item: BenchmarkItemData;
  revealed: boolean;
  reviews: ResponseReviewData[];
}

export interface ReviewSessionDetail {
  id: number;
  benchmark_id: number;
  name: string;
  blind_mode: boolean;
  reveal_policy: RevealPolicy;
  status: string;
  total_traces: number;
  labeled_traces: number;
  open_coding_target: number;
  failure_modes: FailureModeData[];
  items: ReviewSessionItemBlock[];
}

export interface ReviewSessionSummary {
  id: number;
  benchmark_id: number;
  name: string;
  blind_mode: boolean;
  reveal_policy: RevealPolicy;
  status: string;
  total_traces: number;
  labeled_traces: number;
  human_pass_count: number;
}

export interface HoverInspect {
  type: 'point' | 'move' | 'illegal';
  point?: number;
  from?: number;
  to?: number;
  hit?: boolean;
  label?: string;
  reason?: string;
}

export type ExperimentRunStatus =
  | 'queued'
  | 'running'
  | 'completed'
  | 'completed_with_errors'
  | 'cancelled'
  | 'interrupted'
  | 'failed';

export interface PromptTextFields {
  system_prompt: string;
  choose_system_prompt: string;
  task_single: string;
  task_contrast: string;
  task_choose: string;
}

export interface PromptTemplateData extends PromptTextFields {
  id: number;
  name: string;
  version: number;
  label: string;
  notes: string;
  created_at: string;
}

export interface ExperimentRunSummary {
  id: number;
  benchmark_id: number;
  model_provider: string;
  model_id: string;
  effort: string | null;
  model_label: string;
  prompt_label?: string;
  prompt_mode: string;
  board_rep: string;
  framing_mode: string;
  source_app?: string | null;
  imported?: boolean;
  status: ExperimentRunStatus;
  run_error: string | null; // why a failed run stopped; null while hidden by an open blind session
  created_at: string;
  total_items: number;
  n_samples: number;
  expected_responses: number;
  response_count: number;
  // Null while a blind review session that includes this run is open (they would pair with blinded reviews).
  code_eval_pass_count: number | null;
  error_count: number | null;
  first_error: string | null;
  aggregates_hidden: boolean;
  avg_tps: number;
  total_cost_usd: number;
}

export interface ProviderSettings {
  omlx_base_url: string;
  has_omlx_key: boolean;
  openai_base_url: string;
  has_openai_key: boolean;
  has_anthropic_key: boolean;
  has_gemini_key: boolean;
  has_openrouter_key: boolean;
}

/** Options and defaults served by GET /api/meta (backend/neonjudge.toml). */
export interface AppMeta {
  version: string;
  board_reps: Array<{ id: string; label: string }>;
  choose_move_blocked: string[];
  providers: string[];
  defaults: {
    model: { temperature: number; max_tokens: number };
    judge: { temperature: number; max_tokens: number };
    judge_run: { provider: string; model_id: string; few_shot_count: number };
    omlx_base_url: string;
    mock_models: string[];
  };
  ui: { run_poll_interval_ms: number };
}

/** An open-coding journal entry in Axial Coding Studio. */
export interface TaxonomyNote {
  review_id: number;
  session_id: number;
  blind_alias: string;
  verdict: 'pass' | 'fail' | null;
  open_coding_note: string;
  non_model_issue: boolean;
  failure_mode_ids: number[];
  code_eval_passed: boolean;
  annotations: Array<Pick<InlineAnnotationData, 'id' | 'selected_text' | 'category' | 'comment'>>;
}

export interface TaxonomyWorkspace {
  benchmark_id: number;
  failure_modes: FailureModeData[];
  open_notes: TaxonomyNote[];
  total_labeled_traces: number;
  unclustered_failed_count: number;
}

export interface ClusterSuggestion {
  code: string;
  name: string;
  severity: Severity;
  definition: string;
  already_exists: boolean;
  matching_review_ids: number[];
  sample_notes: string[];
}

/** A 95% confidence interval in percent. */
export type Interval = [number, number] | null;

export type SplitKey = 'all' | DatasetSplit;

/** Positive = error present (human FAIL). Rates are null when a split has no such labels. */
export interface ConfusionMatrix<Disagreement> {
  tp: number;
  fp: number;
  tn: number;
  fn: number;
  tpr: number | null;
  tnr: number | null;
  disagreements: Disagreement[];
}

export type SplitValidation<Disagreement> = Record<SplitKey, ConfusionMatrix<Disagreement>>;

interface DisagreementBase {
  type: 'FP' | 'FN';
  review_id: number;
  model_id?: string; // absent while a blind session is open
  dataset_split: DatasetSplit;
  open_coding_note: string;
}

export interface CodeDisagreement extends DisagreementBase {
  blind_alias: string;
  human_verdict: 'pass' | 'fail';
  code_eval_passed: boolean;
}

export interface JudgeDisagreement extends DisagreementBase {
  human_verdict: 'pass' | 'fail';
  judge_verdict: 'pass' | 'fail';
  judge_reasoning: string;
}

/** Blind move selection results of one configuration. */
export interface MoveSelectionStats {
  choices: number;
  scored: number;
  best_rate: number;
  avg_equity_loss: number | null;
  blunder_rate: number;
  blunder_rate_ci: Interval;
  illegal_rate: number;
  missing_rate: number;
  blunder_threshold: number;
}

/** Pass rates of any group of responses (a configuration, board format, prompt mode or archetype). */
export interface PassRateRow {
  total: number;
  labeled: number;
  items: number;
  samples_per_item: number;
  ci: Record<'human_pass_rate' | 'code_eval_pass_rate' | 'blocker_pass_all_rate' | 'full_pass_all_rate', Interval>;
  human_pass_rate: number;
  code_eval_pass_rate: number;
  blocker_pass_all_rate: number;
  full_pass_all_rate: number;
  concepts_hit_pct: number;
  win_rate: number;
  avg_tps: number;
  avg_latency_ms: number;
  total_cost_usd: number;
  cost_per_100_usd: number;
  move_selection: MoveSelectionStats | null;
}

export interface LeaderboardRow extends PassRateRow {
  provider: string;
  model_id: string;
  prompt_mode: string;
  board_rep: string;
  framing_mode: string;
  prompt_label: string;
}

export interface FailureParetoRow {
  id: number;
  code: string;
  name: string;
  severity: Severity;
  count: number;
  by_model?: Record<string, number>; // absent while a blind session is open
}

export interface ArchetypeRow {
  archetype: string;
  models: Array<PassRateRow & { archetype: string; model_id: string }>;
}

/** GET /api/analytics/session/{id}. The per-model sections are empty while `identities_hidden`. */
export interface SessionAnalytics {
  session_id: number;
  session_name: string;
  status: string;
  total_traces: number;
  labeled_traces: number;
  non_model_issue_count: number;
  identities_hidden: boolean;
  leaderboard: LeaderboardRow[];
  code_check_breakdown: Array<{ id: string; name: string; passed: number; total: number; pass_rate: number }>;
  failure_pareto: FailureParetoRow[];
  representation_ablation: Array<PassRateRow & { board_rep: string }>;
  prompt_mode_ablation: Array<PassRateRow & { prompt_mode: string }>;
  prompt_version_ablation: Array<PassRateRow & { prompt_label: string }>;
  archetype_matrix: ArchetypeRow[];
  evaluator_validation: SplitValidation<CodeDisagreement>;
}

/** One LLM-as-Judge run with its validation against the human labels. */
export interface JudgeRun {
  id: number;
  session_id: number;
  benchmark_id: number;
  failure_mode_id: number | null;
  failure_mode_code: string;
  failure_mode_name: string;
  name: string;
  judge_provider: string;
  judge_model_id: string;
  prompt_template: string;
  few_shot_count: number;
  target_splits: DatasetSplit[];
  status: string;
  created_at: string;
  total_judged: number;
  error_count: number;
  total_cost_usd: number;
  validation: SplitValidation<JudgeDisagreement>;
  combined_validation: SplitValidation<never>;
}
