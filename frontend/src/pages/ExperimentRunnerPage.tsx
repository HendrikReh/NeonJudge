import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client';
import { ExternalTracesCard } from '../components/runner/ExternalTracesCard';
import { MatrixBuilder, type ModelChoice } from '../components/runner/MatrixBuilder';
import { ProviderPanel } from '../components/runner/ProviderPanel';
import { ReviewSessionCard } from '../components/runner/ReviewSessionCard';
import { RunsTable } from '../components/runner/RunsTable';
import { isActive } from '../components/runner/runStatus';
import { CARD, cx } from '../components/ui/primitives';
import { useLatest } from '../hooks/useLatest';
import type { AppMeta, BenchmarkSummary, ExperimentRunSummary } from '../types';
import { errorText } from '../utils/errors';

interface Props {
  benchmarks: BenchmarkSummary[];
  activeBenchmarkId: number | null;
  onSelectBenchmark: (id: number) => void;
  onSessionCreated: (sessionId: number) => void;
}

export const ExperimentRunnerPage: React.FC<Props> = ({
  benchmarks,
  activeBenchmarkId,
  onSelectBenchmark,
  onSessionCreated,
}) => {
  const [meta, setMeta] = useState<AppMeta | null>(null);
  const [runs, setRuns] = useState<ExperimentRunSummary[]>([]);
  const [msg, setMsg] = useState('');

  // The offline demo models until a model is added or removed.
  const [chosenModels, setChosenModels] = useState<ModelChoice[] | null>(null);
  const models = chosenModels ?? meta?.defaults.mock_models.map(model_id => ({ provider: 'mock', model_id })) ?? [];
  const addModel = (provider: string, modelId: string) => {
    const model_id = modelId.trim();
    if (!model_id || models.some(m => m.provider === provider && m.model_id === model_id)) return;
    setChosenModels([...models, { provider, model_id }]);
  };

  const latest = useLatest(activeBenchmarkId);
  const loadRuns = useCallback(async () => {
    if (activeBenchmarkId) await latest(api.listRuns(activeBenchmarkId), setRuns);
  }, [activeBenchmarkId, latest]);

  useEffect(() => {
    api.getMeta().then(setMeta).catch(() => {});
  }, []);

  useEffect(() => {
    loadRuns().catch(() => {});
  }, [loadRuns]);

  // Runs execute in the background: poll while any is queued or running.
  const hasActiveRuns = runs.some(isActive);
  useEffect(() => {
    if (!hasActiveRuns) return;
    const timer = window.setInterval(() => loadRuns().catch(() => {}), meta?.ui.run_poll_interval_ms ?? 1500);
    return () => window.clearInterval(timer);
  }, [hasActiveRuns, loadRuns, meta]);

  const handleRunAction = async (action: () => Promise<unknown>) => {
    try {
      await action();
    } catch (err) {
      setMsg(errorText(err));
    }
    await loadRuns().catch(() => {});
  };

  return (
    <div className="space-y-4 text-xs">
      <div className={cx(CARD, 'p-4 flex flex-wrap items-center justify-between gap-3')}>
        <div>
          <h2 className="text-sm font-semibold">2. Experiment Matrix Runner (oMLX + Hyperscalers + Code Evals)</h2>
          <p className="text-slate-400">
            Test Models × Prompt Modes (Position-Only vs. Engine-Grounded) × Board Representations. Deterministic code checks run automatically on every output.
          </p>
        </div>
        <select
          value={activeBenchmarkId ?? ''}
          onChange={e => onSelectBenchmark(Number(e.target.value))}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5"
        >
          {benchmarks.map(b => (
            <option key={b.id} value={b.id}>
              {b.name} ({b.item_count} pos)
            </option>
          ))}
        </select>
      </div>

      {msg && <div className="px-3.5 py-2 rounded-lg border border-sky-800 bg-sky-950/50 text-sky-200">{msg}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-5 space-y-3">
          <ProviderPanel defaultOmlxUrl={meta?.defaults.omlx_base_url ?? ''} onAddModel={addModel} onMessage={setMsg} />
          <ExternalTracesCard benchmarkId={activeBenchmarkId} onImported={loadRuns} onMessage={setMsg} />
          <ReviewSessionCard benchmarkId={activeBenchmarkId} runs={runs} onCreated={onSessionCreated} onMessage={setMsg} />
        </div>
        <div className="lg:col-span-7 space-y-3">
          <MatrixBuilder
            benchmarkId={activeBenchmarkId}
            meta={meta}
            models={models}
            onModels={setChosenModels}
            onAddModel={addModel}
            onLaunched={loadRuns}
            onMessage={setMsg}
          />
          <RunsTable runs={runs} onAction={handleRunAction} />
        </div>
      </div>
    </div>
  );
};
