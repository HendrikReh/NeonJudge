import React, { useRef, useState } from 'react';
import { api } from '../../api/client';
import { errorText } from '../../utils/errors';
import { BUTTON_SECONDARY, CARD, cx } from '../ui/primitives';

/** Export benchmark inputs for an external system (NeonDojo) and import its finished traces. */
export const ExternalTracesCard: React.FC<{
  benchmarkId: number | null;
  onImported: () => Promise<void>;
  onMessage: (msg: string) => void;
}> = ({ benchmarkId, onImported, onMessage }) => {
  const [importing, setImporting] = useState(false);
  const fileInput = useRef<HTMLInputElement | null>(null);

  const handleExportBenchmarkInputs = async () => {
    if (!benchmarkId) {
      onMessage('Select an Eval Set first.');
      return;
    }
    try {
      const manifest = await api.exportBenchmarkInputs(benchmarkId);
      const blob = new Blob([JSON.stringify(manifest, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `benchmark_${benchmarkId}_inputs.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      onMessage(`Exported benchmark #${benchmarkId} inputs (${manifest.item_count ?? 0} positions) for external runs.`);
    } catch (err) {
      onMessage(`Export error: ${errorText(err)}`);
    }
  };

  const handleImportExternalTraces = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setImporting(true);
    try {
      const raw = await file.text();
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        throw new Error('Expected a JSON object with model_id and traces[].');
      }
      const payload: Record<string, unknown> = { ...parsed };
      if (payload.benchmark_id == null) {
        if (!benchmarkId) {
          throw new Error('Select an Eval Set first or include benchmark_id in the JSON file.');
        }
        payload.benchmark_id = benchmarkId;
      }
      const res = await api.importExternalTraces(payload);
      await onImported();
      const label = res.run.prompt_label && res.run.prompt_label !== 'built-in' ? ` (${res.run.prompt_label})` : '';
      onMessage(
        `Imported ${res.imported_traces} external trace(s) from ${res.run.source_app || res.run.model_provider}${label}: ` +
          (res.run.aggregates_hidden
            ? 'code-check results are hidden while a blind review session that includes this run is open.'
            : `${res.run.code_eval_pass_count}/${res.run.response_count} passed deterministic code checks.`)
      );
    } catch (err) {
      onMessage(`Trace import error: ${errorText(err)}`);
    } finally {
      setImporting(false);
      if (fileInput.current) fileInput.current.value = '';
    }
  };

  return (
    <div className={cx(CARD, 'p-4 space-y-2.5')}>
      <h3 className="text-sm font-semibold">External System Traces (NeonDojo → NeonJudge)</h3>
      <p className="text-slate-400">
        Export canonical benchmark positions for <span className="font-mono text-slate-300">NeonDojo</span> (or any external pipeline), then import its finished traces so NeonJudge runs all deterministic code checks and blinded reviews.
      </p>
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={!benchmarkId}
          onClick={handleExportBenchmarkInputs}
          className={cx(BUTTON_SECONDARY, 'flex-1 font-medium disabled:opacity-45')}
        >
          Export Inputs (.json)
        </button>
        <button
          type="button"
          disabled={importing || !benchmarkId}
          onClick={() => fileInput.current?.click()}
          className="flex-1 px-3 py-1.5 rounded-lg bg-violet-700 hover:bg-violet-600 disabled:opacity-45 text-white font-medium"
        >
          {importing ? 'Importing...' : 'Import Traces (.json)'}
        </button>
        <input
          ref={fileInput}
          type="file"
          accept="application/json,.json"
          onChange={handleImportExternalTraces}
          className="hidden"
        />
      </div>
    </div>
  );
};
