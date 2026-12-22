import React from 'react';
import type { BenchmarkSummary, ReviewSessionSummary } from '../../types';
import { evalSetLabel } from '../../utils/labels';
import { FIELD, cx } from '../ui/primitives';

const sessionLabel = (s: ReviewSessionSummary) => `#${s.id} ${s.name} · ${s.labeled_traces}/${s.total_traces} graded`;

/** Which data the page below works on: always the eval set, and the review session where one is used. */
export const ContextBar: React.FC<{
  benchmarks: BenchmarkSummary[];
  benchmarkId: number | null;
  onBenchmark: (id: number) => void;
  /** Left out on pages that do not use a session. */
  sessions?: ReviewSessionSummary[];
  sessionId: number | null;
  onSession: (id: number) => void;
}> = ({ benchmarks, benchmarkId, onBenchmark, sessions, sessionId, onSession }) => {
  const own = sessions?.filter(s => s.benchmark_id === benchmarkId) ?? [];
  const groups = [
    { label: 'In progress', items: own.filter(s => s.status !== 'finalized') },
    { label: 'Finalized', items: own.filter(s => s.status === 'finalized') },
  ].filter(g => g.items.length > 0);
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
      <label className="flex items-center gap-2 min-w-0 max-w-full">
        <span className="text-muted shrink-0">Eval set</span>
        <select value={benchmarkId ?? ''} onChange={e => onBenchmark(Number(e.target.value))} className={cx(FIELD, 'max-w-[26rem] min-w-0')}>
          {benchmarks.map(b => (
            <option key={b.id} value={b.id}>
              {evalSetLabel(b)}
            </option>
          ))}
        </select>
      </label>
      {sessions &&
        (own.length > 0 ? (
          <label className="flex items-center gap-2 min-w-0 max-w-full">
            <span className="text-muted shrink-0">Review session</span>
            <select value={sessionId ?? ''} onChange={e => onSession(Number(e.target.value))} className={cx(FIELD, 'max-w-[34rem] min-w-0')}>
              {groups.map(g => (
                <optgroup key={g.label} label={g.label}>
                  {g.items.map(s => (
                    <option key={s.id} value={s.id}>
                      {sessionLabel(s)}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
          </label>
        ) : (
          <span className="text-muted">No review sessions for this eval set yet</span>
        ))}
    </div>
  );
};
