import React, { useState } from 'react';
import { api } from '../../api/client';
import type { ExperimentRunSummary, RevealPolicy } from '../../types';
import { plural } from '../../utils/labels';
import { Button, FIELD, Field, Select, cx } from '../ui/primitives';
import { useNotify } from '../ui/toast';

/** Start a blinded review session over the ticked runs. */
export const ReviewSessionCard: React.FC<{
  benchmarkId: number;
  runs: ExperimentRunSummary[];
  selected: ReadonlySet<number>;
  onCreated: (sessionId: number) => Promise<void>;
}> = ({ benchmarkId, runs, selected, onCreated }) => {
  const notify = useNotify();
  const [name, setName] = useState('');
  const [revealPolicy, setRevealPolicy] = useState<RevealPolicy>('per_position');
  const [starting, setStarting] = useState(false);
  const chosen = runs.filter(r => selected.has(r.id));
  const responses = chosen.reduce((sum, r) => sum + r.response_count, 0);

  const handleStart = async () => {
    setStarting(true);
    try {
      const s = await api.createSession({
        benchmark_id: benchmarkId,
        name: name.trim() || 'Open Coding Session',
        blind_mode: true,
        reveal_policy: revealPolicy,
        // Every run ticked: send no filter, so responses of runs added later are not left out by accident.
        ...(chosen.length < runs.length ? { run_ids: chosen.map(r => r.id) } : {}),
      });
      await onCreated(s.id);
    } catch (err) {
      notify.error(err, 'Could not start the review session');
      setStarting(false);
    }
  };

  return (
    <div className="px-4 py-3 border-b border-line bg-inset flex flex-wrap items-end gap-3">
      <div className="min-w-44 flex-1">
        <div className="font-semibold">
          {plural(chosen.length, 'run')} ticked, {plural(responses, 'response')} to grade
        </div>
        <div className="text-muted">Model names are hidden and shuffled for every position.</div>
      </div>
      <Field label="Session name">
        <input value={name} onChange={e => setName(e.target.value)} placeholder="Open Coding Session" className={cx(FIELD, 'w-56')} />
      </Field>
      <Field label="Show the models">
        <Select value={revealPolicy} onChange={e => setRevealPolicy(e.target.value as RevealPolicy)}>
          <option value="per_position">Position by position, when I reveal it</option>
          <option value="strict_blind">Only after the whole session is finalized</option>
        </Select>
      </Field>
      <Button disabled={starting || responses === 0} onClick={handleStart}>
        {starting ? 'Starting…' : 'Start blind review'}
      </Button>
    </div>
  );
};
