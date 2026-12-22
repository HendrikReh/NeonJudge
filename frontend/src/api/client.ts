import type {
  AppMeta,
  BenchmarkItemData,
  BenchmarkSummary,
  ClusterSuggestion,
  ExperimentRunSummary,
  FailureModeData,
  ImportedMatchSummary,
  JudgeRun,
  MatchSummary,
  PositionData,
  PromptTemplateData,
  PromptTextFields,
  ProviderSettings,
  ResponseReviewData,
  RevealPolicy,
  ReviewSessionDetail,
  ReviewSessionSummary,
  SessionAnalytics,
  Severity,
  TaxonomyWorkspace,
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

function sendJson<T = unknown>(method: 'POST' | 'PATCH', url: string, body: unknown): Promise<T> {
  return request<T>(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
}

export const api = {
  seedDemo: () => request<{ match_id: number; benchmark_id: number; session_id: number; total_traces: number }>('/api/seed-demo', { method: 'POST' }),

  // Matches
  gnubgStatus: () => request<{ available: boolean }>('/api/matches/gnubg-status'),
  listMatches: () => request<MatchSummary[]>('/api/matches'),
  importMatch: async (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<ImportedMatchSummary>('/api/matches/import', { method: 'POST', body: fd });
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
    sendJson<{ id: number; name: string; description: string }>('POST', '/api/benchmarks', { name, description }),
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
  exportBenchmarkInputs: (id: number) =>
    request<Record<string, unknown>>(`/api/benchmarks/${id}/export-inputs`),
  addBenchmarkItem: (benchmarkId: number, payload: Record<string, unknown>) =>
    sendJson<BenchmarkItemData>('POST', `/api/benchmarks/${benchmarkId}/items`, payload),

  // Experiments & Providers
  getMeta: () => request<AppMeta>('/api/meta'),
  getProviderSettings: () => request<ProviderSettings>('/api/experiments/providers'),
  updateProviderSettings: (payload: Record<string, string>) =>
    sendJson<ProviderSettings>('POST', '/api/experiments/providers', payload),
  discoverOmlxModels: (baseUrl?: string) =>
    request<{ reachable: boolean; base_url: string; models: string[]; error: string | null }>(
      `/api/experiments/omlx/models${baseUrl ? `?base_url=${encodeURIComponent(baseUrl)}` : ''}`
    ),
  /** Queues the matrix and returns at once; poll listRuns for progress. */
  runExperiments: (payload: Record<string, unknown>) =>
    sendJson<{ runs_created: number; runs: ExperimentRunSummary[] }>('POST', '/api/experiments/run', payload),
  importExternalTraces: (payload: Record<string, unknown>) =>
    sendJson<{ imported_traces: number; run: ExperimentRunSummary }>('POST', '/api/experiments/import-traces', payload),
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
    sendJson<PromptTemplateData>('POST', '/api/prompts', payload),
  createPromptVersion: (promptId: number, payload: PromptTextFields & { notes?: string }) =>
    sendJson<PromptTemplateData>('POST', `/api/prompts/${promptId}/versions`, payload),
  deletePrompt: (promptId: number, allVersions = false) =>
    request<{ deleted: number }>(`/api/prompts/${promptId}${allVersions ? '?all_versions=true' : ''}`, {
      method: 'DELETE',
    }),

  // Reviews (Blinded Open Coding & Binary Pass/Fail)
  listSessions: (benchmarkId?: number) =>
    request<ReviewSessionSummary[]>(`/api/reviews/sessions${benchmarkId ? `?benchmark_id=${benchmarkId}` : ''}`),
  /** run_ids limits the session to those runs' responses; omit it to review every run of the benchmark. */
  createSession: (payload: {
    benchmark_id: number;
    name: string;
    blind_mode: boolean;
    reveal_policy: RevealPolicy;
    run_ids?: number[];
  }) =>
    sendJson<{ id: number; total_traces: number }>('POST', '/api/reviews/sessions', payload),
  getSession: (sessionId: number) => request<ReviewSessionDetail>(`/api/reviews/sessions/${sessionId}`),
  updateReview: (reviewId: number, payload: Record<string, unknown>) =>
    sendJson<ResponseReviewData>('PATCH', `/api/reviews/${reviewId}`, payload),
  /** Annotation and ranking calls return the updated review(s), so the page need not reload the session. */
  addAnnotation: (reviewId: number, payload: { selected_text: string; category: string; comment: string }) =>
    sendJson<ResponseReviewData>('POST', `/api/reviews/${reviewId}/annotations`, payload),
  deleteAnnotation: (annotationId: number) =>
    request<ResponseReviewData>(`/api/reviews/annotations/${annotationId}`, { method: 'DELETE' }),
  saveRankings: (sessionId: number, itemId: number, rankings: Array<{ review_id: number; rank_order: number }>) =>
    sendJson<{ reviews: ResponseReviewData[] }>('POST', `/api/reviews/sessions/${sessionId}/items/${itemId}/rank`, { rankings }),
  revealItem: (sessionId: number, itemId: number) =>
    request(`/api/reviews/sessions/${sessionId}/items/${itemId}/reveal`, { method: 'POST' }),
  finalizeSession: (sessionId: number) =>
    request(`/api/reviews/sessions/${sessionId}/finalize`, { method: 'POST' }),

  // Axial Coding Taxonomy
  getTaxonomy: (benchmarkId: number) =>
    request<TaxonomyWorkspace>(`/api/taxonomy/${benchmarkId}`),
  createFailureMode: (benchmarkId: number, payload: { code: string; name: string; definition: string; severity: Severity }) =>
    sendJson<FailureModeData>('POST', `/api/taxonomy/${benchmarkId}`, payload),
  updateFailureMode: (modeId: number, payload: Partial<{ code: string; name: string; definition: string; severity: Severity }>) =>
    sendJson<FailureModeData>('PATCH', `/api/taxonomy/mode/${modeId}`, payload),
  deleteFailureMode: (modeId: number) => request(`/api/taxonomy/mode/${modeId}`, { method: 'DELETE' }),
  assignFailureMode: (benchmarkId: number, failureModeId: number, reviewIds: number[]) =>
    sendJson('POST', `/api/taxonomy/${benchmarkId}/assign`, { failure_mode_id: failureModeId, review_ids: reviewIds }),
  suggestClusters: (benchmarkId: number) =>
    request<{ suggestions: ClusterSuggestion[] }>(`/api/taxonomy/${benchmarkId}/suggest-clusters`, { method: 'POST' }),

  // Analytics & LLM-as-Judge Validation
  getSessionAnalytics: (sessionId: number) => request<SessionAnalytics>(`/api/analytics/session/${sessionId}`),
  getDefaultJudgePrompt: (failureModeId?: number | null) =>
    request<{ failure_mode_id: number | null; prompt_template: string }>(
      `/api/judges/default-prompt${failureModeId ? `?failure_mode_id=${failureModeId}` : ''}`
    ),
  listJudgeRuns: (sessionId: number) => request<JudgeRun[]>(`/api/judges/session/${sessionId}`),
  runLLMJudge: (payload: Record<string, unknown>) =>
    sendJson<JudgeRun>('POST', '/api/judges/run', payload),
};
