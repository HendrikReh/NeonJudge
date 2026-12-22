import React, { useRef, useState } from 'react';
import { api } from '../../api/client';
import { plural } from '../../utils/labels';
import { Button } from '../ui/primitives';
import { useNotify } from '../ui/toast';

/** Export benchmark inputs for an external system (NeonDojo) and import its finished traces. */
export const ExternalTracesCard: React.FC<{
  benchmarkId: number;
  onImported: () => Promise<void>;
}> = ({ benchmarkId, onImported }) => {
  const notify = useNotify();
  const [importing, setImporting] = useState(false);
  const fileInput = useRef<HTMLInputElement | null>(null);

  const handleExportBenchmarkInputs = async () => {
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
      notify(`Exported ${plural(Number(manifest.item_count ?? 0), 'position')} of eval set #${benchmarkId}.`);
    } catch (err) {
      notify.error(err, 'Export failed');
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
      if (payload.benchmark_id == null) payload.benchmark_id = benchmarkId;
      const res = await api.importExternalTraces(payload);
      await onImported();
      const label = res.run.prompt_label && res.run.prompt_label !== 'built-in' ? ` (${res.run.prompt_label})` : '';
      notify(
        `Imported ${plural(res.imported_traces, 'response')} from ${res.run.source_app || res.run.model_provider}${label}. ` +
          (res.run.aggregates_hidden
            ? 'Code-check results stay hidden while a blind review session that includes this run is open.'
            : `${res.run.code_eval_pass_count} of ${res.run.response_count} passed the code checks.`)
      );
    } catch (err) {
      notify.error(err, 'Import failed');
    } finally {
      setImporting(false);
      if (fileInput.current) fileInput.current.value = '';
    }
  };

  return (
    <div className="space-y-2.5">
      <p className="text-muted">
        Export this eval set, answer it in NeonDojo or any other tool, then import the responses to check and grade them here.
      </p>
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" onClick={handleExportBenchmarkInputs}>
          Export positions (.json)
        </Button>
        <Button variant="secondary" disabled={importing} onClick={() => fileInput.current?.click()}>
          {importing ? 'Importing…' : 'Import responses (.json)'}
        </Button>
        <input
          ref={fileInput}
          type="file"
          accept="application/json,.json"
          aria-label="Responses file"
          onChange={handleImportExternalTraces}
          className="hidden"
        />
      </div>
    </div>
  );
};
