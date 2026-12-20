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

export interface GoldConcept {
  id: string;
  text: string;
  core: boolean;
}

export interface BenchmarkItemData {
  id: number;
  benchmark_id: number;
  position_id: number;
  framing_mode: 'single_best' | 'contrast';
  dataset_split: 'train' | 'dev' | 'test';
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
  severity: 'blocker' | 'tolerable';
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
  reveal_policy: 'per_position' | 'strict_blind';
  status: string;
  total_traces: number;
  labeled_traces: number;
  open_coding_target: number;
  failure_modes: FailureModeData[];
  items: ReviewSessionItemBlock[];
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
  defaults: {
    model: { temperature: number; max_tokens: number };
    judge: { temperature: number; max_tokens: number };
    omlx_base_url: string;
    mock_models: string[];
  };
  ui: { run_poll_interval_ms: number };
}
