import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../api/client';
import type { PromptTemplateData, PromptTextFields } from '../types';
import { BUTTON_PRIMARY, BUTTON_SECONDARY, CARD, FIELD, INSET, cx } from '../components/ui/primitives';

const EMPTY_FIELDS: PromptTextFields = {
  system_prompt: '',
  choose_system_prompt: '',
  task_single: '',
  task_contrast: '',
  task_choose: '',
};

const FIELD_META: Array<{
  key: keyof PromptTextFields;
  label: string;
  hint: string;
  rows: number;
}> = [
  {
    key: 'system_prompt',
    label: 'System Prompt — Explain Best Move',
    hint: 'Used for single_best and contrast runs. No placeholders allowed.',
    rows: 4,
  },
  {
    key: 'task_single',
    label: 'Task Instruction — Single Best',
    hint: 'Must include {target_move}. Board state, match score, and (if engine_grounded) equities are assembled by code.',
    rows: 3,
  },
  {
    key: 'task_contrast',
    label: 'Task Instruction — Contrast (Target vs. Blunder)',
    hint: 'Must include both {target_move} and {contrast_move}.',
    rows: 3,
  },
  {
    key: 'choose_system_prompt',
    label: 'System Prompt — Find the Move (Blind)',
    hint: 'Used when Task = Find the move (blind). No placeholders allowed.',
    rows: 4,
  },
  {
    key: 'task_choose',
    label: 'Task Instruction — Find the Move (Blind)',
    hint: 'Must NOT reference {target_move} or {contrast_move} (code-enforced blinding). Keep the `MOVE: <play>` instruction.',
    rows: 3,
  },
];

export const PromptsPage: React.FC = () => {
  const [prompts, setPrompts] = useState<PromptTemplateData[]>([]);
  const [builtIn, setBuiltIn] = useState<PromptTextFields>(EMPTY_FIELDS);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);

  const [name, setName] = useState('');
  const [notes, setNotes] = useState('');
  const [fields, setFields] = useState<PromptTextFields>(EMPTY_FIELDS);

  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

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
    setFields({
      system_prompt: t.system_prompt,
      choose_system_prompt: t.choose_system_prompt,
      task_single: t.task_single,
      task_contrast: t.task_contrast,
      task_choose: t.task_choose,
    });
    setErrorMsg('');
  };

  const startNewPrompt = (seedFields?: PromptTextFields, suggestedName = '') => {
    setCreating(true);
    setSelectedId(null);
    setName(suggestedName);
    setNotes('');
    setFields(seedFields ? { ...seedFields } : { ...builtIn });
    setStatusMsg('');
    setErrorMsg('');
  };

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
    }
  };

  useEffect(() => {
    refresh().catch(err => setErrorMsg(err instanceof Error ? err.message : String(err)));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once; `refresh` changes with every selection
  }, []);

  const handleSave = async () => {
    setSaving(true);
    setStatusMsg('');
    setErrorMsg('');
    try {
      if (creating || !selected) {
        const created = await api.createPrompt({
          name: name.trim(),
          notes: notes.trim(),
          ...fields,
        });
        await refresh(created.id);
        setStatusMsg(`Created "${created.label}".`);
      } else {
        const created = await api.createPromptVersion(selected.id, {
          notes: notes.trim(),
          ...fields,
        });
        await refresh(created.id);
        setStatusMsg(`Saved new immutable version "${created.label}". Past runs keep their own snapshots.`);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (t: PromptTemplateData, allVersions: boolean) => {
    const promptDesc = allVersions
      ? `Delete ALL versions of prompt "${t.name}"? Past runs keep their own prompt snapshot.`
      : `Delete version "${t.label}"? Past runs keep their own prompt snapshot.`;
    if (!window.confirm(promptDesc)) return;

    setStatusMsg('');
    setErrorMsg('');
    try {
      const res = await api.deletePrompt(t.id, allVersions);
      const list = await api.listPrompts();
      setPrompts(list);
      if (list.length === 0) {
        startNewPrompt(builtIn);
      } else if (!list.some(p => p.id === selectedId)) {
        loadEditorFromTemplate(list[0]);
      }
      setStatusMsg(
        allVersions
          ? `Deleted "${t.name}" (${res.deleted} version(s)).`
          : `Deleted "${t.label}".`
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="space-y-4 text-xs">
      <div className={cx(CARD, 'p-4 flex flex-wrap items-center justify-between gap-3')}>
        <div>
          <h2 className="text-sm font-semibold">Prompt Library (Versioned Checkerplay Templates)</h2>
          <p className="text-slate-400">
            Edit system prompts and task wording as immutable versions (<span className="font-mono text-slate-200">v1, v2, ...</span>).
            Runs snapshot the exact prompt they used so deleting versions never breaks history, and Analytics groups by prompt version.
          </p>
        </div>
        <button onClick={() => startNewPrompt(builtIn)} className={BUTTON_PRIMARY}>
          + New Prompt (from Built-in)
        </button>
      </div>

      {statusMsg && (
        <div className="px-3.5 py-2 rounded-lg border border-emerald-800 bg-emerald-950/50 text-emerald-200">
          {statusMsg}
        </div>
      )}
      {errorMsg && (
        <div className="px-3.5 py-2 rounded-lg border border-rose-800 bg-rose-950/50 text-rose-200">
          {errorMsg}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* Left: Grouped Prompt Library */}
        <div className="lg:col-span-4 space-y-3">
          <div className={cx(CARD, 'p-4 space-y-3')}>
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold">Saved Prompts ({prompts.length} version{prompts.length === 1 ? '' : 's'})</h3>
            </div>

            {grouped.length === 0 && (
              <div className="text-slate-400 py-4 text-center">
                No saved prompt templates yet. Create one on the right — runs without a chosen prompt use the built-in wording.
              </div>
            )}

            <div className="space-y-3">
              {grouped.map(group => (
                <div key={group.name} className={cx(INSET, 'space-y-2')}>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-100 truncate">{group.name}</span>
                    <button
                      onClick={() => handleDelete(group.versions[0], true)}
                      className="text-[11px] text-rose-400 hover:text-rose-300 shrink-0"
                      title={`Delete all ${group.versions.length} version(s) of ${group.name}`}
                    >
                      Delete all
                    </button>
                  </div>

                  <div className="space-y-1">
                    {group.versions.map(v => {
                      const active = !creating && selectedId === v.id;
                      return (
                        <div
                          key={v.id}
                          className={cx(
                            'flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg border transition cursor-pointer',
                            active
                              ? 'border-sky-500 bg-sky-950/40 text-slate-100'
                              : 'border-slate-800 bg-slate-900/70 text-slate-300 hover:border-slate-700'
                          )}
                          onClick={() => loadEditorFromTemplate(v)}
                        >
                          <div className="min-w-0">
                            <div className="font-mono flex items-center gap-1.5">
                              <span className="text-violet-300 font-semibold">v{v.version}</span>
                              <span className="text-[11px] text-slate-500">
                                {new Date(v.created_at).toLocaleDateString()}
                              </span>
                            </div>
                            {v.notes && <div className="text-[11px] text-slate-400 truncate">{v.notes}</div>}
                          </div>
                          <button
                            onClick={e => {
                              e.stopPropagation();
                              handleDelete(v, false);
                            }}
                            className="px-1.5 py-0.5 rounded text-slate-400 hover:text-rose-300 hover:bg-rose-950/40 shrink-0"
                            title={`Delete ${v.label}`}
                          >
                            ✕
                          </button>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Right: Prompt Version Editor */}
        <div className="lg:col-span-8">
          <div className={cx(CARD, 'p-4 space-y-4')}>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
              <div>
                <h3 className="text-sm font-semibold">
                  {creating || !selected
                    ? 'Create New Prompt (v1)'
                    : `Editing ${selected.label}`}
                </h3>
                <p className="text-slate-400 text-[11px]">
                  {creating || !selected
                    ? 'Start from the built-in wording and customize any section. Prompt-mode isolation (engine data, board layout, blind choose_move) remains code-enforced.'
                    : `Versions are immutable. Saving creates "${selected.name} v${nextVersionForSelected}" without changing existing runs.`}
                </p>
              </div>
              <div className="flex items-center gap-2">
                {!creating && selected && (
                  <button
                    onClick={() => startNewPrompt(fields, `${selected.name} Copy`)}
                    className={BUTTON_SECONDARY}
                  >
                    Fork as New Prompt
                  </button>
                )}
                <button
                  onClick={() => setFields({ ...builtIn })}
                  className={BUTTON_SECONDARY}
                >
                  Reset to Built-in
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {(creating || !selected) ? (
                <label className="space-y-1">
                  <span className="text-slate-300 font-medium">Prompt Name</span>
                  <input
                    value={name}
                    onChange={e => setName(e.target.value)}
                    placeholder="e.g. Concise Coach, Pip-First Rubric"
                    className={FIELD}
                  />
                </label>
              ) : (
                <div className="space-y-1">
                  <span className="text-slate-400">Target Version</span>
                  <div className="px-2.5 py-1.5 rounded-lg border border-slate-800 bg-slate-950 font-mono text-violet-300">
                    {selected.name} v{nextVersionForSelected}
                  </div>
                </div>
              )}

              <label className="space-y-1">
                <span className="text-slate-300 font-medium">Version Note (optional)</span>
                <input
                  value={notes}
                  onChange={e => setNotes(e.target.value)}
                  placeholder={creating ? 'Initial hypothesis / focus' : 'What changed in this version?'}
                  className={FIELD}
                />
              </label>
            </div>

            <div className="space-y-3">
              {FIELD_META.map(meta => (
                <label key={meta.key} className="block space-y-1">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="text-slate-200 font-medium">{meta.label}</span>
                    <span className="text-[11px] text-slate-400">{meta.hint}</span>
                  </div>
                  <textarea
                    rows={meta.rows}
                    value={fields[meta.key]}
                    onChange={e => setFields({ ...fields, [meta.key]: e.target.value })}
                    className={cx(FIELD, 'font-mono text-xs leading-relaxed')}
                  />
                </label>
              ))}
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-800">
              <button
                disabled={saving || ((creating || !selected) && !name.trim())}
                onClick={handleSave}
                className={cx(BUTTON_PRIMARY, 'disabled:opacity-45')}
              >
                {saving
                  ? 'Saving...'
                  : creating || !selected
                    ? 'Create Prompt (v1)'
                    : `Save as ${selected.name} v${nextVersionForSelected}`}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
