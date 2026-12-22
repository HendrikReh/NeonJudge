import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client';
import { ExternalTracesCard } from '../components/runner/ExternalTracesCard';
import { MatrixBuilder, type ModelChoice } from '../components/runner/MatrixBuilder';
import { ProviderPanel } from '../components/runner/ProviderPanel';
import { ReviewSessionCard } from '../components/runner/ReviewSessionCard';
import { RunsTable } from '../components/runner/RunsTable';
import { isActive } from '../components/runner/runStatus';
import { PageHeader, Section } from '../components/ui/primitives';
import { useNotify } from '../components/ui/toast';
import { useLatest } from '../hooks/useLatest';
import type { AppMeta, ExperimentRunSummary } from '../types';

interface Props {
  benchmarkId: number;
  itemCount: number;
  onSessionCreated: (sessionId: number) => Promise<void>;
}

export const ExperimentRunnerPage: React.FC<Props> = ({ benchmarkId, itemCount, onSessionCreated }) => {
  const notify = useNotify();
  const [meta, setMeta] = useState<AppMeta | null>(null);
  const [runs, setRuns] = useState<ExperimentRunSummary[]>([]);
  const [selectedRuns, setSelectedRuns] = useState<Set<number>>(new Set());

  // The offline demo models until a model is added or removed.
  const [chosenModels, setChosenModels] = useState<ModelChoice[] | null>(null);
  const models = chosenModels ?? meta?.defaults.mock_models.map(model_id => ({ provider: 'mock', model_id })) ?? [];
  const addModel = (provider: string, modelId: string) => {
    const model_id = modelId.trim();
    if (!model_id) return;
    // The first own model replaces the demo ones, which nobody wants mixed into a real run.
    const kept = chosenModels ?? (provider === 'mock' ? models : []);
    if (!kept.some(m => m.provider === provider && m.model_id === model_id)) setChosenModels([...kept, { provider, model_id }]);
  };

  const latest = useLatest(benchmarkId);
  const loadRuns = useCallback(() => latest(api.listRuns(benchmarkId), setRuns), [benchmarkId, latest]);

  useEffect(() => {
    api.getMeta().then(setMeta).catch(err => notify.error(err, 'Could not load the run options'));
  }, [notify]);

  useEffect(() => {
    loadRuns().catch(err => notify.error(err, 'Could not load the runs'));
  }, [loadRuns, notify]);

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
      notify.error(err);
    }
    await loadRuns().catch(() => {});
  };

  return (
    <div className="space-y-4">
      <PageHeader title="Experiments">
        Run models on the eval set. Every response goes through the code checks automatically; then you grade the runs blind.
      </PageHeader>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <div className="lg:col-span-8 min-w-0">
          <MatrixBuilder
            benchmarkId={benchmarkId}
            itemCount={itemCount}
            meta={meta}
            runs={runs}
            models={models}
            onModels={setChosenModels}
            onAddModel={addModel}
            onLaunched={loadRuns}
          />
        </div>
        <div className="lg:col-span-4 min-w-0 space-y-4">
          <Section title="Model connections">
            <ProviderPanel defaultOmlxUrl={meta?.defaults.omlx_base_url ?? ''} onAddModel={addModel} />
          </Section>
          <Section title="Responses from another app">
            <ExternalTracesCard benchmarkId={benchmarkId} onImported={loadRuns} />
          </Section>
        </div>
      </div>

      <RunsTable runs={runs} selected={selectedRuns} onSelected={setSelectedRuns} onAction={handleRunAction}>
        {selectedRuns.size > 0 && (
          <ReviewSessionCard benchmarkId={benchmarkId} runs={runs} selected={selectedRuns} onCreated={onSessionCreated} />
        )}
      </RunsTable>
    </div>
  );
};
