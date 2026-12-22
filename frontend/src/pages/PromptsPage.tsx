import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../api/client';
import type { PromptTemplateData, PromptTextFields } from '../types';
import { plural } from '../utils/labels';
import { Button, FIELD, Field, PageHeader, RemoveButton, Section, cx, useConfirm } from '../components/ui/primitives';
import { useNotify } from '../components/ui/toast';

const EMPTY_FIELDS: PromptTextFields = {
  system_prompt: '',
  choose_system_prompt: '',
  task_single: '',
  task_contrast: '',
  task_choose: '',
};

interface FieldMeta {
  key: keyof PromptTextFields;
  label: string;
  hint: string;
  rows: number;
}

/** The five texts, grouped by the experiment task that uses them. */
const FIELD_GROUPS: Array<{ title: string; description: string; fields: FieldMeta[] }> = [
  {
    title: 'Explain the best play',
    description: 'The board, the score and, for engine-grounded runs, the equities are added automatically.',
    fields: [
      { key: 'system_prompt', label: 'System prompt', hint: 'Plain text, no placeholders.', rows: 5 },
      { key: 'task_single', label: 'Task: why the best move is correct', hint: 'Must contain {target_move}.', rows: 3 },
      {
        key: 'task_contrast',
        label: 'Task: why the best move beats the alternative',
        hint: 'Must contain {target_move} and {contrast_move}.',
        rows: 3,
      },
    ],
  },
  {
    title: 'Find the best play',
    description: 'Blind: the model must never see the answer.',
    fields: [
      { key: 'choose_system_prompt', label: 'System prompt', hint: 'Plain text, no placeholders.', rows: 5 },
      {
        key: 'task_choose',
        label: 'Task: find the move',
        hint: 'Must not mention {target_move} or {contrast_move}. Keep the "MOVE: <play>" line, which is how the answer is read.',
        rows: 3,
      },
    ],
  },
];

const FIELD_KEYS = Object.keys(EMPTY_FIELDS) as Array<keyof PromptTextFields>;
const sameText = (a: PromptTextFields, b: PromptTextFields) => FIELD_KEYS.every(k => a[k] === b[k]);

export const PromptsPage: React.FC = () => {
  const notify = useNotify();
  const { confirm, dialog } = useConfirm();
  const [prompts, setPrompts] = useState<PromptTemplateData[]>([]);
  const [builtIn, setBuiltIn] = useState<PromptTextFields>(EMPTY_FIELDS);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);

  const [name, setName] = useState('');
  const [notes, setNotes] = useState('');
  const [fields, setFields] = useState<PromptTextFields>(EMPTY_FIELDS);

  const [saving, setSaving] = useState(false);
  /** The text the editor was opened with, to tell whether there is anything to save. */
  const [opened, setOpened] = useState<PromptTextFields>(EMPTY_FIELDS);
  const changed = !sameText(fields, opened);

  const grouped = useMemo(() => {
    const map = new Map<string, PromptTemplateData[]>();
    for (const p of prompts) {
      const list = map.get(p.name) ?? [];
      list.push(p);
      map.set(p.name, list);
    }
    return Array.from(map.entries()).map(([groupName, versions]) => ({
      name: groupName,
      versions: [...versions].sort((a, b) => b.version - a.version),
    }));
  }, [prompts]);

  const selected = useMemo(
    () => prompts.find(p => p.id === selectedId) ?? null,
    [prompts, selectedId]
  );

  const nextVersionForSelected = useMemo(() => {
    if (!selected) return 1;
    const sameName = prompts.filter(p => p.name === selected.name);
    const maxV = sameName.reduce((acc, p) => Math.max(acc, p.version), 0);
    return maxV + 1;
  }, [prompts, selected]);

  const loadEditorFromTemplate = (t: PromptTemplateData) => {
    setCreating(false);
    setSelectedId(t.id);
    setName(t.name);
    setNotes('');
    const text = {
      system_prompt: t.system_prompt,
      choose_system_prompt: t.choose_system_prompt,
      task_single: t.task_single,
      task_contrast: t.task_contrast,
      task_choose: t.task_choose,
    };
    setFields(text);
    setOpened(text);
  };

  const startNewPrompt = (seedFields?: PromptTextFields, suggestedName = '') => {
    setCreating(true);
    setSelectedId(null);
    setName(suggestedName);
    setNotes('');
    setFields({ ...(seedFields ?? builtIn) });
    setOpened({ ...builtIn });
  };

  /** Ask before edits are thrown away. */
  const mayLeave = async () =>
    !changed ||
    (await confirm({
      title: 'Discard your changes?',
      body: 'The prompt you are editing has changes that are not saved.',
      action: 'Discard changes',
      danger: true,
    }));

  const refresh = async (selectAfterId?: number | null) => {
    const [list, defaults] = await Promise.all([api.listPrompts(), api.getBuiltInPrompt()]);
    setPrompts(list);
    setBuiltIn(defaults);
    if (selectAfterId) {
      const found = list.find(p => p.id === selectAfterId);
      if (found) {
        loadEditorFromTemplate(found);
        return;
      }
    }
    if (list.length > 0 && !creating) {
      const current = list.find(p => p.id === selectedId) ?? list[0];
      loadEditorFromTemplate(current);
    } else if (list.length === 0) {
      setCreating(true);
      setSelectedId(null);
      setFields({ ...defaults });
      setOpened({ ...defaults });
    }
  };

  useEffect(() => {
    refresh().catch(err => notify.error(err, 'Could not load the prompts'));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once; `refresh` changes with every selection
  }, []);

  const handleSave = async () => {
    setSaving(true);
    try {
      if (creating || !selected) {
        const created = await api.createPrompt({
          name: name.trim(),
          notes: notes.trim(),
          ...fields,
        });
        await refresh(created.id);
        notify(`Created ${created.label}.`);
      } else {
        const created = await api.createPromptVersion(selected.id, {
          notes: notes.trim(),
          ...fields,
        });
        await refresh(created.id);
        notify(`Saved ${created.label}. Earlier runs keep the version they used.`);
      }
    } catch (err) {
      notify.error(err, 'Not saved');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (t: PromptTemplateData, allVersions: boolean) => {
    const versions = prompts.filter(p => p.name === t.name).length;
    const ok = await confirm({
      title: allVersions ? `Delete ${t.name} and ${versions === 1 ? 'its only version' : `all ${versions} versions`}?` : `Delete ${t.label}?`,
      body: 'Finished runs keep the prompt text they used, so results do not change. This cannot be undone.',
      action: allVersions ? 'Delete prompt' : 'Delete version',
      danger: true,
    });
    if (!ok) return;

    try {
      const res = await api.deletePrompt(t.id, allVersions);
      const list = await api.listPrompts();
      setPrompts(list);
      if (list.length === 0) {
        startNewPrompt(builtIn);
      } else if (!list.some(p => p.id === selectedId)) {
        loadEditorFromTemplate(list[0]);
      }
      notify(allVersions ? `Deleted ${t.name} (${plural(res.deleted, 'version')}).` : `Deleted ${t.label}.`);
    } catch (err) {
      notify.error(err, 'Not deleted');
    }
  };

  const isNew = creating || !selected;
  const newLabel = selected ? `${selected.name} v${nextVersionForSelected}` : '';
  const canSave = isNew ? name.trim() !== '' : changed;

  return (
    <div className="space-y-4">
      <PageHeader
        title="Prompts"
        actions={
          <Button
            variant="secondary"
            onClick={async () => {
              if (await mayLeave()) startNewPrompt(builtIn);
            }}
          >
            New prompt
          </Button>
        }
      >
        Save different wordings and compare them on Experiments. Saving always makes a new version, so earlier results stay reproducible.
      </PageHeader>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <Section flush title="Saved prompts" className="lg:col-span-4 lg:sticky lg:top-[4.5rem]">
          {grouped.length === 0 && <p className="p-4 text-muted">None yet. Runs use the built-in wording, which you can start from on the right.</p>}
          <div className="divide-y divide-line">
            {grouped.map(group => (
              <div key={group.name} className="py-3">
                <div className="px-4 flex items-center justify-between gap-2">
                  <h3 className="font-semibold truncate">{group.name}</h3>
                  <Button variant="ghost" size="sm" onClick={() => handleDelete(group.versions[0], true)} aria-label={`Delete ${group.name} and all its versions`}>
                    Delete
                  </Button>
                </div>
                <ul className="mt-1">
                  {group.versions.map(v => {
                    const active = !creating && selectedId === v.id;
                    return (
                      <li key={v.id} className={cx('pl-4 pr-3 flex items-center gap-2', active ? 'bg-accent-tint' : 'hover:bg-raised')}>
                        <button
                          type="button"
                          aria-pressed={active}
                          onClick={async () => {
                            if (!active && (await mayLeave())) loadEditorFromTemplate(v);
                          }}
                          className="flex-1 min-w-0 py-1.5 text-left"
                        >
                          <span className="font-medium">Version {v.version}</span>
                          <span className="text-muted"> · {new Date(v.created_at).toLocaleDateString()}</span>
                          {v.notes && <span className="block text-muted truncate">{v.notes}</span>}
                        </button>
                        {group.versions.length > 1 && <RemoveButton label={`Delete ${v.label}`} onClick={() => handleDelete(v, false)} />}
                      </li>
                    );
                  })}
                </ul>
              </div>
            ))}
          </div>
        </Section>

        <Section
          className="lg:col-span-8 min-w-0"
          title={isNew ? 'New prompt' : selected.label}
          description={isNew ? 'Starts from the built-in wording. Change what you want to test.' : `Your edits are saved as ${newLabel}.`}
          actions={
            <>
              {!isNew && (
                <Button variant="ghost" onClick={() => startNewPrompt(fields, `${selected.name} Copy`)}>
                  Copy as new prompt
                </Button>
              )}
              <Button variant="ghost" disabled={sameText(fields, builtIn)} onClick={() => setFields({ ...builtIn })}>
                Use built-in wording
              </Button>
            </>
          }
        >
          <div className="space-y-6">
            <div className="grid sm:grid-cols-2 gap-3">
              {isNew && (
                <Field label="Name">
                  <input value={name} onChange={e => setName(e.target.value)} placeholder="Concise coach" className={FIELD} />
                </Field>
              )}
              <Field label={isNew ? 'What are you testing? (optional)' : 'What changed? (optional)'} className={isNew ? undefined : 'sm:col-span-2'}>
                <input value={notes} onChange={e => setNotes(e.target.value)} placeholder="Shorter answers, pip count first" className={FIELD} />
              </Field>
            </div>

            {FIELD_GROUPS.map(group => (
              <fieldset key={group.title} className="min-w-0 pt-5 border-t border-line space-y-4">
                <div>
                  <h3 className="text-sm font-semibold">{group.title}</h3>
                  <p className="text-muted">{group.description}</p>
                </div>
                {group.fields.map(meta => (
                  <Field key={meta.key} label={meta.label} hint={meta.hint}>
                    <textarea
                      rows={meta.rows}
                      value={fields[meta.key]}
                      onChange={e => setFields({ ...fields, [meta.key]: e.target.value })}
                      className={cx(FIELD, 'font-mono leading-relaxed [field-sizing:content] max-h-[28rem]')}
                    />
                  </Field>
                ))}
              </fieldset>
            ))}
          </div>

          <div className="sticky bottom-0 -mx-4 -mb-4 mt-5 px-4 py-3 rounded-b-xl border-t border-line-strong bg-panel flex flex-wrap items-center justify-end gap-3">
            <span className="text-muted">{isNew ? (name.trim() ? '' : 'Give it a name to save it') : changed ? 'Unsaved changes' : 'No changes to save'}</span>
            <Button disabled={saving || !canSave} onClick={handleSave}>
              {saving ? 'Saving…' : isNew ? 'Create prompt' : `Save as ${newLabel}`}
            </Button>
          </div>
        </Section>
      </div>
      {dialog}
    </div>
  );
};
