import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from '../api/client';
import { SeverityDot } from '../components/review/ResponseCard';
import { FailureModeForm, type FailureModeDraft } from '../components/taxonomy/FailureModeForm';
import { Badge, Button, Card, EmptyState, FIELD, Notice, PageHeader, Section, Select, cx, useConfirm } from '../components/ui/primitives';
import { useNotify } from '../components/ui/toast';
import { useLatest } from '../hooks/useLatest';
import type { ClusterSuggestion, FailureModeData, ReviewSessionSummary, TaxonomyNote, TaxonomyWorkspace } from '../types';
import { plural } from '../utils/labels';

interface Props {
  benchmarkId: number;
  sessions: ReviewSessionSummary[];
}

/** 'untagged' = failed without a failure mode; a number = tagged with that mode. */
type NoteFilter = 'all' | 'untagged' | number;

const isUntaggedFail = (n: TaxonomyNote) => n.verdict === 'fail' && n.failure_mode_ids.length === 0;

export const AxialCodingPage: React.FC<Props> = ({ benchmarkId, sessions }) => {
  const notify = useNotify();
  const { confirm, dialog: confirmDialog } = useConfirm();
  const [data, setData] = useState<TaxonomyWorkspace | null>(null);
  const [suggestions, setSuggestions] = useState<ClusterSuggestion[] | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  const [filter, setFilter] = useState<NoteFilter>('all');
  const [query, setQuery] = useState('');
  /** null: closed; 'new': create; a mode: edit it. */
  const [editing, setEditing] = useState<FailureModeData | 'new' | null>(null);

  const latest = useLatest(benchmarkId);
  const load = useCallback(() => latest(api.getTaxonomy(benchmarkId), setData), [benchmarkId, latest]);

  useEffect(() => {
    load().catch(err => notify.error(err, 'Could not load the failure modes'));
  }, [load, notify]);

  /** Run a change, reload, and report. Resolves to whether it worked. */
  const change = async (action: () => Promise<unknown>, success?: string) => {
    try {
      await action();
      await load();
      if (success) notify(success);
      return true;
    } catch (err) {
      notify.error(err, 'Not saved');
      return false;
    }
  };

  const modes = useMemo(() => [...(data?.failure_modes ?? [])].sort((a, b) => (b.count ?? 0) - (a.count ?? 0)), [data]);
  const notes = useMemo(() => data?.open_notes ?? [], [data]);
  const q = query.trim().toLowerCase();
  const shownNotes = notes.filter(
    n =>
      (filter === 'all' || (filter === 'untagged' ? isUntaggedFail(n) : n.failure_mode_ids.includes(filter))) &&
      (!q || [n.open_coding_note, ...n.annotations.map(a => a.selected_text)].some(t => t.toLowerCase().includes(q)))
  );

  const handleSuggest = async () => {
    setSuggesting(true);
    try {
      setSuggestions((await api.suggestClusters(benchmarkId)).suggestions);
    } catch (err) {
      notify.error(err, 'No suggestions');
    } finally {
      setSuggesting(false);
    }
  };

  const dropSuggestion = (s: ClusterSuggestion) => setSuggestions(prev => (prev ?? []).filter(x => x.code !== s.code));

  const handleAccept = async (s: ClusterSuggestion) => {
    const ok = await change(async () => {
      const { code, name, definition, severity } = s;
      const mode = modes.find(m => m.code === s.code) ?? (await api.createFailureMode(benchmarkId, { code, name, definition, severity }));
      await api.assignFailureMode(benchmarkId, mode.id, s.matching_review_ids);
    }, `Tagged ${plural(s.matching_review_ids.length, 'response')} with "${s.name}".`);
    if (ok) dropSuggestion(s);
  };

  const handleSaveMode = (draft: FailureModeDraft) =>
    editing === 'new'
      ? change(() => api.createFailureMode(benchmarkId, draft), `Created "${draft.name}".`)
      : change(() => api.updateFailureMode((editing as FailureModeData).id, draft), `Saved "${draft.name}".`);

  const handleDelete = async (m: FailureModeData) => {
    const ok = await confirm({
      title: `Delete "${m.name}"?`,
      body: m.count
        ? `${plural(m.count, 'response')} will lose this tag. Your verdicts and notes stay. This cannot be undone.`
        : 'No response uses it. This cannot be undone.',
      action: 'Delete failure mode',
      danger: true,
    });
    if (!ok) return;
    if (await change(() => api.deleteFailureMode(m.id), `Deleted "${m.name}".`)) setFilter(f => (f === m.id ? 'all' : f));
  };

  const toggleTag = (n: TaxonomyNote, fmId: number) => {
    const ids = n.failure_mode_ids;
    const next = ids.includes(fmId) ? ids.filter(x => x !== fmId) : [...ids, fmId];
    return change(() => api.updateReview(n.review_id, { failure_mode_ids: next }));
  };

  if (!data) return <p className="py-10 text-center text-muted">Loading failure modes…</p>;

  const topCount = Math.max(1, ...modes.map(m => m.count ?? 0));
  const untagged = data.unclustered_failed_count;

  return (
    <div className="space-y-4">
      <PageHeader
        title="Failure modes"
        actions={
          <Button variant="secondary" onClick={() => setEditing('new')}>
            New failure mode…
          </Button>
        }
      >
        Read your review notes, name the problems that keep coming back, and tag each response with them (axial coding). The counts tell you what to fix first.
      </PageHeader>

      {notes.length > 0 && (
        <Notice
          tone={untagged > 0 ? 'warn' : 'neutral'}
          action={
            <Button variant={untagged > 0 ? 'primary' : 'secondary'} disabled={suggesting} onClick={handleSuggest}>
              {suggesting ? 'Reading notes…' : 'Suggest from my notes'}
            </Button>
          }
        >
          {untagged > 0
            ? `${plural(untagged, 'failed response')} still without a failure mode, out of ${data.total_labeled_traces} graded.`
            : `All failed responses are tagged (${data.total_labeled_traces} graded).`}
        </Notice>
      )}

      {suggestions !== null && (
        <Section
          title="Suggestions"
          description={
            suggestions.length
              ? 'Found by matching your notes. Nothing changes until you accept one.'
              : 'No recurring problem found. Write notes on more failed responses, then try again.'
          }
          actions={
            <Button variant="ghost" onClick={() => setSuggestions(null)}>
              Close
            </Button>
          }
        >
          <ul className="grid md:grid-cols-2 gap-x-8 gap-y-5">
            {suggestions.map(s => (
              <li key={s.code} className="space-y-1.5">
                <div className="font-semibold">
                  <SeverityDot severity={s.severity} /> {s.name}
                </div>
                <p className="text-soft">{s.definition}</p>
                {s.sample_notes.length > 0 && (
                  <ul className="text-muted list-disc pl-5">
                    {s.sample_notes.map((sn, idx) => (
                      <li key={idx}>“{sn}”</li>
                    ))}
                  </ul>
                )}
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <Button size="sm" onClick={() => handleAccept(s)}>
                    {s.already_exists ? 'Tag' : 'Create and tag'} {plural(s.matching_review_ids.length, 'response')}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => dropSuggestion(s)}>
                    Dismiss
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        </Section>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <Section
          flush
          className="lg:col-span-5 lg:sticky lg:top-[4.5rem]"
          title={`Failure modes (${modes.length})`}
          description={
            <>
              <SeverityDot severity="blocker" /> blocker <span className="mx-1" /> <SeverityDot severity="tolerable" /> tolerable. Click one to see its responses.
            </>
          }
        >
          {modes.length === 0 ? (
            <EmptyState title="No failure modes yet">Read your notes on the right first. When the same problem shows up a second time, give it a name.</EmptyState>
          ) : (
            <ul className="divide-y divide-line lg:max-h-[calc(100vh-11rem)] overflow-y-auto">
              {modes.map(m => {
                const on = filter === m.id;
                const count = m.count ?? 0;
                return (
                  <li key={m.id} className={cx('px-4 py-2.5', on && 'bg-accent-tint')}>
                    <button type="button" aria-pressed={on} onClick={() => setFilter(on ? 'all' : m.id)} className="w-full text-left">
                      <span className="flex items-baseline justify-between gap-3">
                        <span className="font-semibold">
                          <SeverityDot severity={m.severity} /> <span className="sr-only">{m.severity}: </span>
                          {m.name}
                        </span>
                        <span className="font-semibold tabular-nums">{count}</span>
                      </span>
                      <span aria-hidden className="block mt-1.5 h-1 rounded-full bg-raised">
                        <span className="block h-full rounded-full bg-accent-hover" style={{ width: `${(100 * count) / topCount}%` }} />
                      </span>
                    </button>
                    {on && (
                      <div className="mt-2 flex flex-wrap items-end justify-between gap-2">
                        <p className="text-soft max-w-[48ch]">{m.definition || 'No definition yet.'}</p>
                        <div className="flex gap-1">
                          <Button size="sm" variant="ghost" onClick={() => setEditing(m)}>
                            Edit
                          </Button>
                          <Button size="sm" variant="ghost" onClick={() => handleDelete(m)}>
                            Delete
                          </Button>
                        </div>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </Section>

        <section aria-label="Review notes" className="lg:col-span-7 min-w-0 space-y-3">
          {notes.length === 0 ? (
            <Card>
              <EmptyState title="No review notes yet">Grade some responses on the Review page and write down what went wrong. Your notes show up here.</EmptyState>
            </Card>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-semibold mr-auto">
                  Review notes ({shownNotes.length === notes.length ? notes.length : `${shownNotes.length} of ${notes.length}`})
                </h2>
                <Select
                  aria-label="Which notes"
                  className="w-auto! max-w-64"
                  value={String(filter)}
                  onChange={e => setFilter(['all', 'untagged'].includes(e.target.value) ? (e.target.value as NoteFilter) : Number(e.target.value))}
                >
                  <option value="all">All notes</option>
                  <option value="untagged">Failed, not tagged yet</option>
                  <optgroup label="Tagged with">
                    {modes.map(m => (
                      <option key={m.id} value={m.id}>
                        {m.name}
                      </option>
                    ))}
                  </optgroup>
                </Select>
                <input
                  type="search"
                  aria-label="Search notes"
                  value={query}
                  onChange={e => setQuery(e.target.value)}
                  placeholder="Search notes"
                  className={cx(FIELD, 'w-44!')}
                />
              </div>
              {shownNotes.length === 0 ? (
                <Card>
                  <EmptyState title={filter === 'untagged' && !q ? 'Every failed response is tagged' : 'No note matches'} />
                </Card>
              ) : (
                <Card className="divide-y divide-line">
                  {shownNotes.map(n => (
                    <NoteRow
                      key={n.review_id}
                      note={n}
                      modes={modes}
                      sessionName={sessions.find(s => s.id === n.session_id)?.name ?? ''}
                      onToggle={fmId => toggleTag(n, fmId)}
                    />
                  ))}
                </Card>
              )}
            </>
          )}
        </section>
      </div>

      {editing !== null && <FailureModeForm mode={editing === 'new' ? null : editing} onSave={handleSaveMode} onClose={() => setEditing(null)} />}
      {confirmDialog}
    </div>
  );
};

/** One reviewed response: the note, its evidence, and its tags with a menu to add more. */
const NoteRow: React.FC<{
  note: TaxonomyNote;
  modes: FailureModeData[];
  sessionName: string;
  onToggle: (fmId: number) => void;
}> = ({ note: n, modes, sessionName, onToggle }) => {
  const tagged = modes.filter(m => n.failure_mode_ids.includes(m.id));
  const rest = modes.filter(m => !n.failure_mode_ids.includes(m.id));
  return (
    <article className="px-4 py-3 space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={n.verdict ?? 'neutral'}>{n.verdict === 'pass' ? '✓ Pass' : n.verdict === 'fail' ? '✕ Fail' : 'Not graded'}</Badge>
        {!n.code_eval_passed && <Badge tone="warn">Code check failed</Badge>}
        {n.non_model_issue && <Badge>Not the model’s fault</Badge>}
        <span className="text-muted min-w-0 truncate" title={sessionName}>
          {n.blind_alias} · session #{n.session_id}
        </span>
      </div>
      {n.open_coding_note ? <p className="text-sm text-pretty max-w-[78ch]">{n.open_coding_note}</p> : <p className="text-muted">No note written.</p>}
      {n.annotations.length > 0 && (
        <ul className="space-y-1">
          {n.annotations.map(a => (
            <li key={a.id} className="text-muted line-clamp-2" title={a.selected_text}>
              <span className="text-soft font-medium">{a.category}:</span> “{a.selected_text}”
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-center gap-1.5">
        {tagged.map(m => (
          <span
            key={m.id}
            className={cx(
              'inline-flex items-center gap-1 pl-2.5 pr-1 rounded-full border font-medium',
              m.severity === 'blocker' ? 'bg-fail-tint border-fail text-fail-ink' : 'bg-warn-tint border-warn text-warn-ink'
            )}
          >
            {m.name}
            <button type="button" aria-label={`Remove tag ${m.name}`} title="Remove tag" onClick={() => onToggle(m.id)} className="w-5 h-5 rounded-full hover:bg-raised">
              ✕
            </button>
          </span>
        ))}
        {rest.length > 0 && (
          <Select aria-label="Add a failure mode" className="w-auto! max-w-56 py-0.5!" value="" onChange={e => onToggle(Number(e.target.value))}>
            <option value="" disabled>
              + Add tag
            </option>
            {rest.map(m => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </Select>
        )}
      </div>
    </article>
  );
};
