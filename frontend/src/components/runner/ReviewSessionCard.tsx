import React, { useState } from 'react';
import { api } from '../../api/client';
import type { ExperimentRunSummary, RevealPolicy } from '../../types';
import { errorText } from '../../utils/errors';
import { CARD, FIELD, cx } from '../ui/primitives';

/** Start a blinded review session over a choice of the benchmark's runs. */
export const ReviewSessionCard: React.FC<{
  benchmarkId: number | null;
  runs: ExperimentRunSummary[];
  onCreated: (sessionId: number) => void;
  onMessage: (msg: string) => void;
}> = ({ benchmarkId, runs, onCreated, onMessage }) => {
  const [sessionName, setSessionName] = useState('Open Coding Session');
  const [revealPolicy, setRevealPolicy] = useState<RevealPolicy>('per_position');
  // Runs to include in a new review session: completed runs by default, the user's ticks override.
  const [runChoice, setRunChoice] = useState<Record<number, boolean>>({});
  const runIncluded = (r: ExperimentRunSummary) => runChoice[r.id] ?? r.status === 'completed';
  const includedRunIds = runs.filter(runIncluded).map(r => r.id);

  const handleCreateReviewSession = async () => {
    if (!benchmarkId || includedRunIds.length === 0) return;
    try {
      const s = await api.createSession({
        benchmark_id: benchmarkId,
        name: sessionName.trim() || 'Open Coding Session',
        blind_mode: true,
        reveal_policy: revealPolicy,
        // Every run ticked: send no filter, so responses of runs added later are not left out by accident.
        ...(includedRunIds.length < runs.length ? { run_ids: includedRunIds } : {}),
      });
      onCreated(s.id);
    } catch (err) {
      onMessage(`Review session error: ${errorText(err)}`);
    }
  };

  return (
    <div className={cx(CARD, 'p-4 space-y-2.5')}>
      <h3 className="text-sm font-semibold">Start Blinded Open Coding Session</h3>
      <p className="text-slate-400">Shuffles model aliases independently per position so you can evaluate traces without brand bias.</p>
      <input value={sessionName} onChange={e => setSessionName(e.target.value)} className={FIELD} />
      <select value={revealPolicy} onChange={e => setRevealPolicy(e.target.value as RevealPolicy)} className={FIELD}>
        <option value="per_position">Reveal Per Position (default)</option>
        <option value="strict_blind">Strict Blind (lock identities until finalized)</option>
      </select>
      {runs.length > 0 && (
        <fieldset className="min-w-0 space-y-1">
          <legend className="text-slate-400">
            Runs to review ({includedRunIds.length}/{runs.length}) · completed runs are ticked by default
          </legend>
          <div className="max-h-40 overflow-y-auto rounded-lg border border-slate-800 divide-y divide-slate-800">
            {runs.map(r => (
              <label key={r.id} className="flex items-center gap-2 px-2 py-1 font-mono text-[11px] cursor-pointer hover:bg-slate-900">
                <input
                  type="checkbox"
                  checked={runIncluded(r)}
                  onChange={e => setRunChoice(prev => ({ ...prev, [r.id]: e.target.checked }))}
                />
                <span className="flex-1 min-w-0 truncate" title={`${r.model_provider}: ${r.model_label} · ${r.prompt_mode} · ${r.board_rep}`}>
                  {r.model_label} · {r.prompt_mode} · {r.board_rep}
                </span>
                <span className={cx('shrink-0', r.status === 'completed' ? 'text-emerald-400' : 'text-amber-400')}>{r.status}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )}
      <button
        onClick={handleCreateReviewSession}
        disabled={includedRunIds.length === 0}
        className="w-full py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 disabled:cursor-not-allowed text-white font-semibold"
      >
        {runs.length === 0
          ? 'No runs to review yet'
          : includedRunIds.length === 0
            ? 'Tick at least one run to review'
            : 'Launch Blinded Trace Review →'}
      </button>
    </div>
  );
};
