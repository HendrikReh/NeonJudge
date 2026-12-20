import type {
  AppMeta,
  BenchmarkItemData,
  BenchmarkSummary,
  ExperimentRunSummary,
  FailureModeData,
  InlineAnnotationData,
  MatchSummary,
  PositionData,
  PromptTemplateData,
  PromptTextFields,
  ProviderSettings,
  ResponseReviewData,
  ReviewSessionDetail,
} from '../types';

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, init);
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      const err = await resp.json();
      detail = err.detail || JSON.stringify(err);
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  seedDemo: () => request<{ match_id: number; benchmark_id: number; session_id: number; total_traces: number }>('/api/seed-demo', { method: 'POST' }),

  // Matches
  gnubgStatus: () => request<{ available: boolean }>('/api/matches/gnubg-status'),
  listMatches: () => request<MatchSummary[]>('/api/matches'),
  importMatch: async (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<MatchSummary>('/api/matches/import', { method: 'POST', body: fd });
  },
  listMatchPositions: (matchId: number, params: { hide_forced?: boolean; contact_only?: boolean; min_equity_loss?: number }) => {
    const qs = new URLSearchParams();
    if (params.hide_forced !== undefined) qs.set('hide_forced', String(params.hide_forced));
    if (params.contact_only) qs.set('contact_only', 'true');
    if (params.min_equity_loss !== undefined && !Number.isNaN(params.min_equity_loss)) {
      qs.set('min_equity_loss', String(params.min_equity_loss));
    }
    return request<PositionData[]>(`/api/matches/${matchId}/positions?${qs.toString()}`);
  },
  analyzePositionGnubg: (positionId: number, ply = 2) =>
    request<PositionData>(`/api/matches/positions/${positionId}/analyze-gnubg?ply=${ply}`, { method: 'POST' }),

  // Benchmarks
  listBenchmarks: () => request<BenchmarkSummary[]>('/api/benchmarks'),
  createBenchmark: (name: string, description: string) =>
    request<{ id: number; name: string; description: string }>('/api/benchmarks', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, description }),
    }),
  seedStratifiedBenchmark: () =>
    request<{ match_id: number; benchmark_id: number; name: string; item_count: number; splits: Record<string, number> }>(
      '/api/benchmarks/seed-stratified',
      { method: 'POST' }
    ),
  seedXgV2Benchmark: () =>
    request<{ match_id: number; benchmark_id: number; name: string; item_count: number; splits: Record<string, number> }>(
      '/api/benchmarks/seed-xg-v2',
      { method: 'POST' }
    ),
  getBenchmark: (id: number) =>
    request<{ id: number; name: string; description: string; items: BenchmarkItemData[] }>(`/api/benchmarks/${id}`),
  exportBenchmarkInputs: (id: number) =>
    request<Record<string, unknown>>(`/api/benchmarks/${id}/export-inputs`),
  addBenchmarkItem: (benchmarkId: number, payload: Record<string, unknown>) =>
    request<BenchmarkItemData>(`/api/benchmarks/${benchmarkId}/items`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updateBenchmarkItem: (itemId: number, payload: Record<string, unknown>) =>
    request<BenchmarkItemData>(`/api/benchmarks/items/${itemId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  // Experiments & Providers
  getMeta: () => request<AppMeta>('/api/meta'),
  getProviderSettings: () => request<ProviderSettings>('/api/experiments/providers'),
  updateProviderSettings: (payload: Record<string, string>) =>
    request<ProviderSettings>('/api/experiments/providers', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  discoverOmlxModels: (baseUrl?: string) =>
    request<{ reachable: boolean; base_url: string; models: string[]; error: string | null }>(
      `/api/experiments/omlx/models${baseUrl ? `?base_url=${encodeURIComponent(baseUrl)}` : ''}`
    ),
  /** Queues the matrix and returns at once; poll listRuns for progress. */
  runExperiments: (payload: Record<string, unknown>) =>
    request<{ runs_created: number; runs: ExperimentRunSummary[] }>('/api/experiments/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  importExternalTraces: (payload: Record<string, unknown>) =>
    request<{ imported_traces: number; run: ExperimentRunSummary }>('/api/experiments/import-traces', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  listRuns: (benchmarkId?: number) =>
    request<ExperimentRunSummary[]>(`/api/experiments/runs${benchmarkId ? `?benchmark_id=${benchmarkId}` : ''}`),
  cancelRun: (runId: number) =>
    request<ExperimentRunSummary>(`/api/experiments/runs/${runId}/cancel`, { method: 'POST' }),
  resumeRun: (runId: number) =>
    request<ExperimentRunSummary>(`/api/experiments/runs/${runId}/resume`, { method: 'POST' }),

  // Prompt Library (Versioned Checkerplay Prompt Templates)
  listPrompts: () => request<PromptTemplateData[]>('/api/prompts'),
  getBuiltInPrompt: () => request<PromptTextFields>('/api/prompts/built-in'),
  createPrompt: (payload: PromptTextFields & { name: string; notes?: string }) =>
    request<PromptTemplateData>('/api/prompts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  createPromptVersion: (promptId: number, payload: PromptTextFields & { notes?: string }) =>
    request<PromptTemplateData>(`/api/prompts/${promptId}/versions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deletePrompt: (promptId: number, allVersions = false) =>
    request<{ deleted: number }>(`/api/prompts/${promptId}${allVersions ? '?all_versions=true' : ''}`, {
      method: 'DELETE',
    }),

  // Reviews (Blinded Open Coding & Binary Pass/Fail)
  listSessions: (benchmarkId?: number) =>
    request<
      Array<{
        id: number;
        benchmark_id: number;
        name: string;
        blind_mode: boolean;
        reveal_policy: string;
        status: string;
        total_traces: number;
        labeled_traces: number;
        human_pass_count: number;
      }>
    >(`/api/reviews/sessions${benchmarkId ? `?benchmark_id=${benchmarkId}` : ''}`),
  /** run_ids limits the session to those runs' responses; omit it to review every run of the benchmark. */
  createSession: (payload: {
    benchmark_id: number;
    name: string;
    blind_mode: boolean;
    reveal_policy: string;
    run_ids?: number[];
  }) =>
    request<{ id: number; total_traces: number }>('/api/reviews/sessions', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  getSession: (sessionId: number) => request<ReviewSessionDetail>(`/api/reviews/sessions/${sessionId}`),
  updateReview: (reviewId: number, payload: Record<string, unknown>) =>
    request<ResponseReviewData>(`/api/reviews/${reviewId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  addAnnotation: (reviewId: number, payload: { selected_text: string; category: string; comment: string }) =>
    request<InlineAnnotationData>(`/api/reviews/${reviewId}/annotations`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteAnnotation: (annotationId: number) =>
    request(`/api/reviews/annotations/${annotationId}`, { method: 'DELETE' }),
  saveRankings: (sessionId: number, itemId: number, rankings: Array<{ review_id: number; rank_order: number }>) =>
    request(`/api/reviews/sessions/${sessionId}/items/${itemId}/rank`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ rankings }),
    }),
  revealItem: (sessionId: number, itemId: number) =>
    request(`/api/reviews/sessions/${sessionId}/items/${itemId}/reveal`, { method: 'POST' }),
  finalizeSession: (sessionId: number) =>
    request(`/api/reviews/sessions/${sessionId}/finalize`, { method: 'POST' }),

  // Axial Coding Taxonomy
  getTaxonomy: (benchmarkId: number) =>
    request<{
      benchmark_id: number;
      failure_modes: FailureModeData[];
      open_notes: Array<{
        review_id: number;
        session_id: number;
        blind_alias: string;
        verdict: string | null;
        open_coding_note: string;
        non_model_issue: boolean;
        failure_mode_ids: number[];
        code_eval_passed: boolean;
        annotations: InlineAnnotationData[];
      }>;
      total_labeled_traces: number;
      unclustered_failed_count: number;
    }>(`/api/taxonomy/${benchmarkId}`),
  createFailureMode: (benchmarkId: number, payload: { code: string; name: string; definition: string; severity: string }) =>
    request<FailureModeData>(`/api/taxonomy/${benchmarkId}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteFailureMode: (modeId: number) => request(`/api/taxonomy/mode/${modeId}`, { method: 'DELETE' }),
  assignFailureMode: (benchmarkId: number, failureModeId: number, reviewIds: number[]) =>
    request(`/api/taxonomy/${benchmarkId}/assign`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ failure_mode_id: failureModeId, review_ids: reviewIds }),
    }),
  suggestClusters: (benchmarkId: number) =>
    request<{
      suggestions: Array<{
        code: string;
        name: string;
        severity: string;
        definition: string;
        already_exists: boolean;
        matching_review_ids: number[];
        sample_notes: string[];
      }>;
    }>(`/api/taxonomy/${benchmarkId}/suggest-clusters`, { method: 'POST' }),

  // Analytics & LLM-as-Judge Validation
  getSessionAnalytics: (sessionId: number) => request<any>(`/api/analytics/session/${sessionId}`),
  getDefaultJudgePrompt: (failureModeId?: number | null) =>
    request<{ failure_mode_id: number | null; prompt_template: string }>(
      `/api/judges/default-prompt${failureModeId ? `?failure_mode_id=${failureModeId}` : ''}`
    ),
  listJudgeRuns: (sessionId: number) => request<any[]>(`/api/judges/session/${sessionId}`),
  runLLMJudge: (payload: Record<string, unknown>) =>
    request<any>('/api/judges/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteJudgeRun: (judgeRunId: number) => request(`/api/judges/${judgeRunId}`, { method: 'DELETE' }),
};
