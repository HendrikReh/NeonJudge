import React, { useCallback, useEffect, useState } from 'react';
import { api } from './api/client';
import { AnalyticsDashboardPage } from './pages/AnalyticsDashboardPage';
import { AxialCodingPage } from './pages/AxialCodingPage';
import { ExperimentRunnerPage } from './pages/ExperimentRunnerPage';
import { ExpertReviewPage } from './pages/ExpertReviewPage';
import { ImportPickerPage } from './pages/ImportPickerPage';
import { PromptsPage } from './pages/PromptsPage';
import type { BenchmarkSummary, ReviewSessionSummary } from './types';

type TabKey = 'import' | 'prompts' | 'runner' | 'review' | 'axial' | 'analytics';

export const App: React.FC = () => {
  const [tab, setTab] = useState<TabKey>('review');
  const [benchmarks, setBenchmarks] = useState<BenchmarkSummary[]>([]);
  const [activeBenchmarkId, setActiveBenchmarkId] = useState<number | null>(null);
  const [sessions, setSessions] = useState<ReviewSessionSummary[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<number | null>(null);
  const [seeding, setSeeding] = useState(false);

  const refreshBenchmarks = useCallback(async () => {
    const bms = await api.listBenchmarks();
    setBenchmarks(bms);
    if (bms.length) setActiveBenchmarkId(prev => prev ?? bms[0].id);
  }, []);

  const refreshSessions = useCallback(async (bmId?: number | null) => {
    const s = await api.listSessions(bmId ?? undefined);
    setSessions(s);
    if (s.length) setActiveSessionId(prev => prev ?? s[0].id);
  }, []);

  useEffect(() => {
    refreshBenchmarks().catch(() => {});
    refreshSessions().catch(() => {});
  }, [refreshBenchmarks, refreshSessions]);

  const handleSeedDemo = async () => {
    setSeeding(true);
    try {
      const res = await api.seedDemo();
      await refreshBenchmarks();
      setActiveBenchmarkId(res.benchmark_id);
      await refreshSessions(res.benchmark_id);
      setActiveSessionId(res.session_id);
      setTab('review');
    } finally {
      setSeeding(false);
    }
  };

  const tabs: Array<{ id: TabKey; label: string }> = [
    { id: 'import', label: '1. Import & Picker' },
    { id: 'prompts', label: 'Prompts' },
    { id: 'runner', label: '2. Experiment Runner' },
    { id: 'review', label: '3. Open Coding Review' },
    { id: 'axial', label: '4. Axial Coding Studio' },
    { id: 'analytics', label: '5. Pass-All & TPR/TNR' },
  ];

  const activeSession = sessions.find(s => s.id === activeSessionId) ?? null;

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      <header className="sticky top-0 z-40 bg-slate-900/95 backdrop-blur border-b border-slate-800 px-4 py-2.5">
        <div className="max-w-[1560px] mx-auto space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-3">
              <img src="/neonjudge-logo.svg" alt="NeonJudge" className="w-8 h-8 rounded-lg shrink-0" />
              <div>
                <div className="text-sm font-semibold leading-tight">NeonJudge — Backgammon LLM Evaluator</div>
                <div className="text-xs text-slate-400">Hamel Evals FAQ · Binary Pass/Fail · Open → Axial Coding · oMLX + Hyperscalers</div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs">
              {sessions.length > 0 && (
                <label className="flex items-center gap-1.5">
                  <span className="text-slate-400 shrink-0">Session</span>
                  <select
                    aria-label="Active review session"
                    value={activeSessionId ?? ''}
                    onChange={e => setActiveSessionId(Number(e.target.value))}
                    title={
                      activeSession
                        ? `${activeSession.name} (${activeSession.labeled_traces}/${activeSession.total_traces})`
                        : undefined
                    }
                    className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 min-w-[320px] sm:min-w-[420px] max-w-[600px] w-full sm:w-auto"
                  >
                    {sessions.map(s => (
                      <option key={s.id} value={s.id}>
                        {s.name} ({s.labeled_traces}/{s.total_traces})
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <button
                disabled={seeding}
                onClick={handleSeedDemo}
                className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white font-medium whitespace-nowrap shrink-0"
              >
                {seeding ? 'Seeding...' : 'Seed Demo Workspace'}
              </button>
            </div>
          </div>

          <nav className="inline-flex flex-wrap items-center gap-1 bg-slate-950 border border-slate-800 rounded-lg p-0.5 text-xs">
            {tabs.map(t => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`px-2.5 py-1.5 rounded-md font-medium transition ${
                  tab === t.id ? 'bg-sky-600 text-white' : 'text-slate-400 hover:text-slate-100'
                }`}
              >
                {t.label}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <main className="flex-1 max-w-[1560px] w-full mx-auto px-4 py-4">
        {tab === 'import' && (
          <ImportPickerPage
            benchmarks={benchmarks}
            activeBenchmarkId={activeBenchmarkId}
            onSelectBenchmark={setActiveBenchmarkId}
            onRefreshBenchmarks={refreshBenchmarks}
          />
        )}
        {tab === 'prompts' && <PromptsPage />}
        {tab === 'runner' && (
          <ExperimentRunnerPage
            benchmarks={benchmarks}
            activeBenchmarkId={activeBenchmarkId}
            onSelectBenchmark={setActiveBenchmarkId}
            onSessionCreated={async sid => {
              await refreshSessions(activeBenchmarkId);
              setActiveSessionId(sid);
              setTab('review');
            }}
          />
        )}
        {tab === 'review' && (
          <ExpertReviewPage
            sessionId={activeSessionId}
            onOpenAnalytics={() => setTab('analytics')}
            onLabeledChange={(sid, labeled) =>
              setSessions(prev => prev.map(s => (s.id === sid ? { ...s, labeled_traces: labeled } : s)))
            }
          />
        )}
        {tab === 'axial' && <AxialCodingPage benchmarkId={activeBenchmarkId} />}
        {tab === 'analytics' && <AnalyticsDashboardPage sessionId={activeSessionId} />}
      </main>
    </div>
  );
};
