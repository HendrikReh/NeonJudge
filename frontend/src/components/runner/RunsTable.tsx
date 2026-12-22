import React, { useState } from 'react';
import { api } from '../../api/client';
import type { ExperimentRunSummary } from '../../types';
import { humanize, plural, promptModeLabel } from '../../utils/labels';
import { Badge, Button, EmptyState, FIELD, ProgressBar, Section, cx } from '../ui/primitives';
import { RESUMABLE, RUN_STATUS, isActive } from './runStatus';

const FIRST_ROWS = 12;

const searchText = (r: ExperimentRunSummary) =>
  [`#${r.id}`, r.model_provider, r.model_label, r.prompt_label, promptModeLabel(r.prompt_mode), humanize(r.board_rep), RUN_STATUS[r.status]?.label]
    .join(' ')
    .toLowerCase();

/** All runs of the eval set. Ticked runs go into the next review session. */
export const RunsTable: React.FC<{
  runs: ExperimentRunSummary[];
  selected: ReadonlySet<number>;
  onSelected: (ids: Set<number>) => void;
  onAction: (action: () => Promise<unknown>) => void;
  /** Shown under the heading, above the rows. */
  children?: React.ReactNode;
}> = ({ runs, selected, onSelected, onAction, children }) => {
  const [query, setQuery] = useState('');
  const [showAll, setShowAll] = useState(false);
  const q = query.trim().toLowerCase();
  const matching = q ? runs.filter(r => searchText(r).includes(q)) : runs;
  const shown = showAll || q ? matching : matching.slice(0, FIRST_ROWS);
  const allShownTicked = shown.length > 0 && shown.every(r => selected.has(r.id));

  const setTicked = (list: ExperimentRunSummary[], on: boolean) => {
    const next = new Set(selected);
    for (const r of list) {
      if (on) next.add(r.id);
      else next.delete(r.id);
    }
    onSelected(next);
  };

  return (
    <Section
      flush
      title={`Runs (${runs.length})`}
      description="Tick the runs you want to grade, then start a review session."
      actions={
        runs.length > 0 && (
          <>
            <input
              type="search"
              aria-label="Filter runs"
              value={query}
              onChange={e => setQuery(e.target.value)}
              placeholder="Filter by model, prompt, status"
              className={cx(FIELD, 'w-60')}
            />
            <Button variant="secondary" onClick={() => setTicked(matching.filter(r => r.status === 'completed'), true)}>
              Tick all completed
            </Button>
            <Button variant="ghost" disabled={selected.size === 0} onClick={() => onSelected(new Set())}>
              Clear
            </Button>
          </>
        )
      }
    >
      {children}
      {runs.length === 0 ? (
        <EmptyState title="No runs yet">Choose models above and start your first run. It appears here with live progress.</EmptyState>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-line text-muted">
                <th className="py-2 pl-4 pr-2 w-8">
                  <input
                    type="checkbox"
                    aria-label="Tick all runs shown"
                    checked={allShownTicked}
                    onChange={e => setTicked(shown, e.target.checked)}
                    className="accent-sky-500 align-middle"
                  />
                </th>
                <th className="py-2 px-2 font-medium">Run</th>
                <th className="py-2 px-2 font-medium">Status</th>
                <th className="py-2 px-2 font-medium">Prompt and board</th>
                <th className="py-2 px-2 font-medium text-right">Code checks passed</th>
                <th className="py-2 px-2 font-medium text-right">Speed</th>
                <th className="py-2 pl-2 pr-4 font-medium text-right">Cost</th>
              </tr>
            </thead>
            <tbody>
              {shown.map(r => (
                <RunRow key={r.id} run={r} ticked={selected.has(r.id)} onTick={on => setTicked([r], on)} onAction={onAction} />
              ))}
              {shown.length === 0 && (
                <tr>
                  <td colSpan={7} className="py-6 text-center text-muted">
                    No run matches “{query}”.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
      {matching.length > shown.length && (
        <div className="p-2 text-center border-t border-line">
          <Button variant="ghost" onClick={() => setShowAll(true)}>
            Show {matching.length - shown.length} older runs
          </Button>
        </div>
      )}
    </Section>
  );
};

const RunRow: React.FC<{
  run: ExperimentRunSummary;
  ticked: boolean;
  onTick: (on: boolean) => void;
  onAction: (action: () => Promise<unknown>) => void;
}> = ({ run: r, ticked, onTick, onAction }) => {
  const status = RUN_STATUS[r.status] ?? { label: humanize(r.status), tone: 'neutral' as const };
  const incomplete = r.response_count < r.expected_responses;
  return (
    <tr className={cx('border-b border-line last:border-0 align-top', ticked && 'bg-accent-tint')}>
      <td className="py-2.5 pl-4 pr-2">
        <input
          type="checkbox"
          aria-label={`Tick run ${r.id}, ${r.model_label}`}
          checked={ticked}
          onChange={e => onTick(e.target.checked)}
          className="accent-sky-500 align-middle"
        />
      </td>
      <td className="py-2.5 px-2 max-w-[24rem]">
        <div className="font-medium break-words">{r.model_label}</div>
        <div className="text-muted">
          #{r.id} · {r.model_provider}
          {r.framing_mode === 'choose_move' && ' · find the move'}
          {r.n_samples > 1 && ` · ${r.n_samples} samples per position`}
          {r.imported && ' · imported'}
        </div>
        {r.run_error && <div className="mt-1 text-fail-ink break-words">Stopped: {r.run_error}</div>}
        {!!r.error_count && (
          <div className="mt-1 text-fail-ink line-clamp-2" title={r.first_error || ''}>
            {plural(r.error_count, 'error')}: {r.first_error}
          </div>
        )}
      </td>
      <td className="py-2.5 px-2 min-w-40">
        <Badge tone={status.tone}>{status.label}</Badge>
        {(incomplete || isActive(r)) && (
          <div className="mt-1.5 flex items-center gap-2">
            <ProgressBar value={r.response_count} max={r.expected_responses} label={`Progress of run ${r.id}`} className="flex-1" />
            <span className="text-muted tabular-nums">
              {r.response_count}/{r.expected_responses}
            </span>
          </div>
        )}
        {isActive(r) && (
          <Button variant="ghost" size="sm" className="mt-1 -ml-2" onClick={() => onAction(() => api.cancelRun(r.id))}>
            Cancel run
          </Button>
        )}
        {RESUMABLE.includes(r.status) && (
          <Button variant="ghost" size="sm" className="mt-1 -ml-2" onClick={() => onAction(() => api.resumeRun(r.id))}>
            Resume run
          </Button>
        )}
      </td>
      <td className="py-2.5 px-2">
        <div>{promptModeLabel(r.prompt_mode)}</div>
        <div className="text-muted">
          {humanize(r.board_rep)}
          {r.prompt_label && r.prompt_label !== 'built-in' && ` · prompt ${r.prompt_label}`}
        </div>
      </td>
      <td className="py-2.5 px-2 text-right tabular-nums">
        {r.aggregates_hidden ? (
          <span className="text-muted" title="Hidden while a blind review session that includes this run is open.">
            Hidden while blind
          </span>
        ) : (
          <span className={r.code_eval_pass_count === r.response_count ? undefined : 'text-warn-ink'}>
            {r.code_eval_pass_count} of {r.response_count}
          </span>
        )}
      </td>
      <td className="py-2.5 px-2 text-right tabular-nums text-soft whitespace-nowrap">{r.avg_tps} tok/s</td>
      <td className="py-2.5 pl-2 pr-4 text-right tabular-nums text-soft">${r.total_cost_usd.toFixed(3)}</td>
    </tr>
  );
};
