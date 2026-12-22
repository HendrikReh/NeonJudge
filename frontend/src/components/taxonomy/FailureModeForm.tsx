import React, { useState } from 'react';
import type { FailureModeData, Severity } from '../../types';
import { Button, FIELD, Field, Modal, Select } from '../ui/primitives';

export interface FailureModeDraft {
  code: string;
  name: string;
  definition: string;
  severity: Severity;
}

const toCode = (text: string) =>
  text
    .toUpperCase()
    .replace(/[^A-Z0-9]+/g, '_')
    .slice(0, 24);

/** Create a failure mode, or edit `mode`. Resolves `onSave` to false to keep the dialog open. */
export const FailureModeForm: React.FC<{
  mode: FailureModeData | null;
  onSave: (draft: FailureModeDraft) => Promise<boolean>;
  onClose: () => void;
}> = ({ mode, onSave, onClose }) => {
  const [name, setName] = useState(mode?.name ?? '');
  const [definition, setDefinition] = useState(mode?.definition ?? '');
  const [severity, setSeverity] = useState<Severity>(mode?.severity ?? 'blocker');
  const [code, setCode] = useState(mode?.code ?? '');
  const [saving, setSaving] = useState(false);

  const save = async () => {
    setSaving(true);
    const ok = await onSave({ code: toCode(code.trim() || name.trim()), name: name.trim(), definition: definition.trim(), severity });
    setSaving(false);
    if (ok) onClose();
  };

  return (
    <Modal
      title={mode ? 'Edit failure mode' : 'New failure mode'}
      size="sm"
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={saving || !name.trim()} onClick={save}>
            {mode ? 'Save changes' : 'Create failure mode'}
          </Button>
        </>
      }
    >
      <Field label="Name">
        <input value={name} onChange={e => setName(e.target.value)} placeholder="Miscounts return shots" className={FIELD} />
      </Field>
      <Field label="When does it apply?" hint="Clear enough that two people would tag the same responses.">
        <textarea
          rows={3}
          value={definition}
          onChange={e => setDefinition(e.target.value)}
          placeholder="States a number of hitting rolls that is wrong for this board."
          className={FIELD}
        />
      </Field>
      <Field
        label="Severity"
        hint={severity === 'blocker' ? 'A response with a blocker never counts as blocker pass-all.' : 'Counted, but only lowers full pass-all.'}
      >
        <Select value={severity} onChange={e => setSeverity(e.target.value as Severity)}>
          <option value="blocker">Blocker</option>
          <option value="tolerable">Tolerable</option>
        </Select>
      </Field>
      <Field label="Code (optional)" hint="Short id for exports and judges. Made from the name if empty.">
        <input value={code} onChange={e => setCode(e.target.value)} placeholder={toCode(name.trim()) || 'MISCOUNTS_SHOTS'} className={`${FIELD} font-mono`} />
      </Field>
    </Modal>
  );
};
