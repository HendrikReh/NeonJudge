import React from 'react';
import { api } from '../../api/client';
import type { ExperimentRunStatus, ExperimentRunSummary } from '../../types';
import { CARD, cx } from '../ui/primitives';
import { isActive } from './runStatus';

const RESUMABLE: ExperimentRunStatus[] = ['cancelled', 'interrupted', 'failed'];
const STATUS_STYLE: Record<ExperimentRunStatus, string> = {
  queued: 'text-slate-400',
  running: 'text-sky-300',
  completed: 'text-emerald-400',
  completed_with_errors: 'text-amber-300',
  cancelled: 'text-slate-400',
  interrupted: 'text-amber-300',
  failed: 'text-rose-400',
};

/** Status, a progress bar while active, and Cancel / Resume for a background run. */
const RunProgress: React.FC<{
  run: ExperimentRunSummary;
  onAction: (action: () => Promise<unknown>) => void;
}> = ({ run, onAction }) => {
  const pct = run.expected_responses ? Math.round((100 * run.response_count) / run.expected_responses) : 0;
  const active = isActive(run);
  return (
    <div className="max-w-[340px] text-[11px] space-y-1">
      <div className="flex items-center gap-2">
        <span className={STATUS_STYLE[run.status] ?? 'text-slate-400'}>{run.status.replace(/_/g, ' ')}</span>
        <span className="text-slate-400">
          {run.response_count}/{run.expected_responses}
          {run.n_samples > 1 && ` (${run.n_samples}× per position)`}
        </span>
      </div>
      {(active || RESUMABLE.includes(run.status)) && (
        <div className="flex items-center gap-2">
          <div className="h-1.5 flex-1 rounded-full bg-slate-800 overflow-hidden">
            <div className="h-full bg-sky-500 transition-all" style={{ width: `${pct}%` }} />
          </div>
          {active ? (
            <button onClick={() => onAction(() => api.cancelRun(run.id))} className="text-rose-300 hover:text-rose-200">
              Cancel
            </button>
          ) : (
            <button onClick={() => onAction(() => api.resumeRun(run.id))} className="text-sky-300 hover:text-sky-200">
              Resume
            </button>
          )}
        </div>
      )}
    </div>
  );
};

export const RunsTable: React.FC<{
  runs: ExperimentRunSummary[];
  onAction: (action: () => Promise<unknown>) => void;
}> = ({ runs, onAction }) => (
  <div className={cx(CARD, 'overflow-hidden')}>
    <div className="px-4 py-2.5 border-b border-slate-800 font-semibold">Experiment Runs ({runs.length})</div>
    <div className="overflow-x-auto">
      <table className="w-full text-left border-collapse">
        <thead>
          <tr className="border-b border-slate-800 text-slate-400 bg-slate-950/60">
            <th className="py-2 px-3">Model</th>
            <th className="py-2 px-2">Prompt</th>
            <th className="py-2 px-2">Board Rep</th>
            <th className="py-2 px-2 text-right">Code Evals</th>
            <th className="py-2 px-3 text-right">Speed / Cost</th>
          </tr>
        </thead>
        <tbody>
          {runs.map(r => (
            <tr key={r.id} className="border-b border-slate-800/70">
              <td className="py-2 px-3 font-mono">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span>
                    {r.model_provider}: <span className="text-slate-100">{r.model_label}</span>
                  </span>
                  {r.imported && (
                    <span className="px-1.5 py-0.5 rounded bg-violet-950/70 border border-violet-700/60 text-[10px] text-violet-200">
                      imported
                    </span>
                  )}
                </div>
                <RunProgress run={r} onAction={onAction} />
                {r.run_error && (
                  <div className="text-[11px] text-rose-400 break-words max-w-[340px]">Run stopped: {r.run_error}</div>
                )}
                {r.error_count != null && r.error_count > 0 && (
                  <div className="text-[11px] text-rose-400 truncate max-w-[340px]" title={r.first_error || ''}>
                    {r.error_count} error(s): {r.first_error}
                  </div>
                )}
              </td>
              <td className="py-2 px-2 font-mono text-slate-300">
                <div>{r.prompt_mode}</div>
                {r.prompt_label && r.prompt_label !== 'built-in' && (
                  <div className="text-[11px] text-violet-300">prompt {r.prompt_label}</div>
                )}
              </td>
              <td className="py-2 px-2 font-mono text-slate-300">{r.board_rep}</td>
              <td className="py-2 px-2 text-right font-mono">
                {r.aggregates_hidden ? (
                  <span
                    className="text-slate-500"
                    title="Pass and error counts are hidden while a blind review session that includes this run is open."
                  >
                    hidden
                  </span>
                ) : (
                  <span className={r.code_eval_pass_count === r.response_count ? 'text-emerald-400' : 'text-rose-400'}>
                    {r.code_eval_pass_count}/{r.response_count} pass
                  </span>
                )}
              </td>
              <td className="py-2 px-3 text-right font-mono text-slate-400">
                {r.avg_tps} tok/s · ${r.total_cost_usd.toFixed(3)}
              </td>
            </tr>
          ))}
          {runs.length === 0 && (
            <tr>
              <td colSpan={5} className="py-6 text-center text-slate-500">No runs yet for this Eval Set.</td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  </div>
);
