import React, { useState } from 'react';
import type { BenchmarkSummary } from '../../types';
import { Button, Modal } from '../ui/primitives';

export type SampleSet = 'v1' | 'xg_v2';

const SAMPLES: Array<{ id: SampleSet; name: string; namePrefix: string; text: string }> = [
  {
    id: 'xg_v2',
    name: 'Real tournament blunders',
    namePrefix: 'NeonJudge Real XG Blunders Benchmark v2',
    text: '18 blunders from nine 13-point matches, analyzed by eXtreme Gammon. The best starting point.',
  },
  {
    id: 'v1',
    name: 'Mixed game phases',
    namePrefix: 'NeonJudge Stratified Checkerplay Benchmark v1',
    text: '18 positions from opening to bear-off, checked by GNU Backgammon at 2-ply.',
  },
];

/** Ready-made eval sets. Loading one twice makes a second copy, so it shows which ones exist already. */
export const SampleSetsDialog: React.FC<{
  benchmarks: BenchmarkSummary[];
  onLoad: (sample: SampleSet) => Promise<void>;
  onOpen: (benchmarkId: number) => void;
  onClose: () => void;
}> = ({ benchmarks, onLoad, onOpen, onClose }) => {
  const [loading, setLoading] = useState<SampleSet | null>(null);
  const load = async (id: SampleSet) => {
    setLoading(id);
    await onLoad(id);
    setLoading(null);
  };
  return (
    <Modal title="Sample eval sets" onClose={onClose}>
      <ul className="divide-y divide-line">
        {SAMPLES.map(s => {
          const existing = benchmarks.filter(b => b.name.startsWith(s.namePrefix));
          return (
            <li key={s.id} className="py-3 first:pt-0 last:pb-0 flex flex-wrap items-center justify-between gap-3">
              <div className="max-w-[46ch]">
                <div className="font-semibold">{s.name}</div>
                <div className="text-muted">{s.text}</div>
                {existing.length > 0 && <div className="mt-1 text-soft">You already have it as {existing.map(b => `#${b.id}`).join(', ')}.</div>}
              </div>
              <div className="flex gap-2">
                {existing.length > 0 && <Button onClick={() => onOpen(existing[0].id)}>Use #{existing[0].id}</Button>}
                <Button variant={existing.length ? 'ghost' : 'primary'} disabled={loading !== null} onClick={() => load(s.id)}>
                  {loading === s.id ? 'Loading…' : existing.length ? 'Load a copy' : 'Load'}
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
    </Modal>
  );
};
