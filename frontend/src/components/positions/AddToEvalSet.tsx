import React, { useState } from 'react';
import { api } from '../../api/client';
import type { BenchmarkSummary, DatasetSplit, ItemFraming, PositionData } from '../../types';
import { FRAMING_LABEL, plural } from '../../utils/labels';
import { Button, FIELD, Field, Modal, Section, Select, cx } from '../ui/primitives';
import { useNotify } from '../ui/toast';

const ARCHETYPES = [
  'Opening',
  'Blitz',
  'Prime',
  'Holding',
  'Backgame',
  'Contact',
  'Race / Bearoff',
  'Match-Score Critical',
];

const SPLIT_HINT: Record<DatasetSplit, string> = {
  train: 'Examples for LLM judges. About 10–20% of the set.',
  dev: 'For tuning prompts and judges. About 40–45%.',
  test: 'Kept untouched for the final check. About 40–45%.',
};

/** Adds the selected position to the current eval set, with its question, split, tags and key concepts. */
export const AddToEvalSet: React.FC<{
  position: PositionData;
  target: BenchmarkSummary | null;
  onChanged: () => Promise<void>;
  onCreated: (benchmarkId: number) => void;
}> = ({ position, target, onChanged, onCreated }) => {
  const notify = useNotify();
  const [framing, setFraming] = useState<ItemFraming>('contrast');
  const [split, setSplit] = useState<DatasetSplit>('dev');
  const [tags, setTags] = useState<string[]>([]);
  const [conceptsText, setConceptsText] = useState('');
  const [saving, setSaving] = useState(false);
  const [newName, setNewName] = useState<string | null>(null);

  const handleAdd = async () => {
    if (!target) return;
    const concepts = conceptsText
      .split('\n')
      .map(s => s.trim())
      .filter(Boolean)
      .map((text, idx) => ({ id: `gc${idx + 1}`, text, core: true }));
    setSaving(true);
    try {
      await api.addBenchmarkItem(target.id, {
        position_id: position.id,
        framing_mode: framing,
        dataset_split: split,
        archetype_tags: tags,
        gold_checklist: concepts,
      });
      await onChanged();
      setConceptsText('');
      setTags([]);
      notify(`Added game ${position.game_num}, move ${position.move_num} to ${target.name} (${split}).`);
    } catch (err) {
      notify.error(err, 'Position not added');
    } finally {
      setSaving(false);
    }
  };

  const handleCreate = async () => {
    const name = newName?.trim();
    if (!name) return;
    try {
      const bm = await api.createBenchmark(name, 'Curated backgammon checkerplay eval set');
      await onChanged();
      onCreated(bm.id);
      setNewName(null);
      notify(`Created "${bm.name}". New positions go there now.`);
    } catch (err) {
      notify.error(err, 'Eval set not created');
    }
  };

  return (
    <Section
      title="Add to eval set"
      description={
        target ? (
          <>
            Goes into <span className="text-ink font-medium">{target.name}</span>, which has {plural(target.item_count, 'position')}.
          </>
        ) : (
          'Create an eval set first. It collects the positions every model is tested on.'
        )
      }
      actions={
        <Button variant={target ? 'secondary' : 'primary'} onClick={() => setNewName('')}>
          New eval set…
        </Button>
      }
    >
      {target && (
        <div className="space-y-4">
          <div className="grid sm:grid-cols-2 gap-3">
            <Field label="Question for the model">
              <Select value={framing} onChange={e => setFraming(e.target.value as ItemFraming)}>
                {(Object.keys(FRAMING_LABEL) as ItemFraming[]).map(f => (
                  <option key={f} value={f}>
                    {FRAMING_LABEL[f]}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Split" hint={SPLIT_HINT[split]}>
              <Select value={split} onChange={e => setSplit(e.target.value as DatasetSplit)}>
                {(['train', 'dev', 'test'] as const).map(s => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <div role="group" aria-label="Position type">
            <div className="mb-1 text-soft font-medium">Position type (optional)</div>
            <div className="flex flex-wrap gap-1.5">
              {ARCHETYPES.map(t => {
                const on = tags.includes(t);
                return (
                  <button
                    key={t}
                    type="button"
                    aria-pressed={on}
                    onClick={() => setTags(on ? tags.filter(x => x !== t) : [...tags, t])}
                    className={cx(
                      'px-2.5 py-1 rounded-full border',
                      on ? 'bg-accent-tint border-accent-ink text-ink' : 'bg-inset border-line-strong text-soft hover:border-muted'
                    )}
                  >
                    {on && <span aria-hidden>✓ </span>}
                    {t}
                  </button>
                );
              })}
            </div>
          </div>
          <Field label="Key concepts a good answer covers (optional)" hint="One per line. Start with few and add more once you have read some responses.">
            <textarea
              rows={2}
              value={conceptsText}
              onChange={e => setConceptsText(e.target.value)}
              placeholder={'Making the 5-point comes first\nGammons count double at this score'}
              className={FIELD}
            />
          </Field>
          <div className="flex justify-end">
            <Button disabled={saving} onClick={handleAdd}>
              {saving ? 'Adding…' : 'Add position'}
            </Button>
          </div>
        </div>
      )}
      {newName !== null && (
        <Modal
          title="New eval set"
          size="sm"
          onClose={() => setNewName(null)}
          footer={
            <>
              <Button variant="secondary" onClick={() => setNewName(null)}>
                Cancel
              </Button>
              <Button disabled={!newName.trim()} onClick={handleCreate}>
                Create eval set
              </Button>
            </>
          }
        >
          <Field label="Name">
            <input
              value={newName}
              onChange={e => setNewName(e.target.value)}
              onKeyDown={e => {
                if (e.key === 'Enter') void handleCreate();
              }}
              placeholder="e.g. Holding game decisions"
              className={FIELD}
            />
          </Field>
        </Modal>
      )}
    </Section>
  );
};
