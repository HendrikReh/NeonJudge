import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client';
import { useLatest } from '../hooks/useLatest';
import type { ClusterSuggestion, FailureModeData, Severity, TaxonomyNote } from '../types';
import { BUTTON_PRIMARY, CARD, FIELD, INSET, cx } from '../components/ui/primitives';

interface Props {
  benchmarkId: number | null;
}

export const AxialCodingPage: React.FC<Props> = ({ benchmarkId }) => {
  const [modes, setModes] = useState<FailureModeData[]>([]);
  const [notes, setNotes] = useState<TaxonomyNote[]>([]);
  const [stats, setStats] = useState({ total: 0, unclustered: 0 });
  const [suggestions, setSuggestions] = useState<ClusterSuggestion[]>([]);
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [definition, setDefinition] = useState('');
  const [severity, setSeverity] = useState<Severity>('blocker');
  const [msg, setMsg] = useState('');

  const latest = useLatest(benchmarkId);

  const load = useCallback(async () => {
    if (!benchmarkId) return;
    await latest(api.getTaxonomy(benchmarkId), data => {
      setModes(data.failure_modes);
      setNotes(data.open_notes);
      setStats({ total: data.total_labeled_traces, unclustered: data.unclustered_failed_count });
    });
  }, [benchmarkId, latest]);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  const handleAddMode = async () => {
    if (!benchmarkId || !name.trim()) return;
    const slug = (code.trim() || name.trim()).toUpperCase().replace(/[^A-Z0-9]+/g, '_').slice(0, 24);
    await api.createFailureMode(benchmarkId, {
      code: slug,
      name: name.trim(),
      definition: definition.trim(),
      severity,
    });
    setCode('');
    setName('');
    setDefinition('');
    await load();
  };

  const handleSuggest = async () => {
    if (!benchmarkId) return;
    const res = await api.suggestClusters(benchmarkId);
    setSuggestions(res.suggestions);
    setMsg(
      res.suggestions.length
        ? `Proposed ${res.suggestions.length} candidate cluster(s) from your Open Coding notes. Review & accept or reject below.`
        : 'No recurring failure clusters detected yet — write Open Coding notes on failed traces first.'
    );
  };

  const handleAcceptSuggestion = async (s: ClusterSuggestion) => {
    if (!benchmarkId) return;
    let targetMode = modes.find(m => m.code === s.code);
    if (!targetMode) {
      targetMode = await api.createFailureMode(benchmarkId, {
        code: s.code,
        name: s.name,
        definition: s.definition,
        severity: s.severity,
      });
    }
    await api.assignFailureMode(benchmarkId, targetMode.id, s.matching_review_ids);
    setSuggestions(prev => prev.filter(x => x.code !== s.code));
    await load();
    setMsg(`Accepted "${s.name}" and tagged ${s.matching_review_ids.length} trace(s).`);
  };

  const toggleAssign = async (reviewId: number, currentIds: number[], fmId: number) => {
    const next = currentIds.includes(fmId) ? currentIds.filter(x => x !== fmId) : [...currentIds, fmId];
    await api.updateReview(reviewId, { failure_mode_ids: next });
    await load();
  };

  if (!benchmarkId) {
    return <div className="p-8 text-center text-xs text-slate-400">Select or seed an Eval Set first.</div>;
  }

  return (
    <div className="space-y-4 text-xs">
      <div className={cx(CARD, 'p-4 flex flex-wrap items-center justify-between gap-3')}>
        <div>
          <h2 className="text-sm font-semibold">4. Axial Coding Studio — Emergent Failure Taxonomy</h2>
          <p className="text-slate-400">
            Hamel Evals FAQ Step 3: Cluster your Open Coding journals into crisp binary failure modes (<span className="text-rose-300 font-medium">Blocker</span> vs <span className="text-amber-300 font-medium">Tolerable</span>) and count frequencies until theoretical saturation.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 font-mono">
            Labeled: {stats.total} · Unclustered Fails: {stats.unclustered}
          </span>
          <button onClick={handleSuggest} className={BUTTON_PRIMARY}>
            Suggest Clusters from Notes
          </button>
        </div>
      </div>

      {msg && <div className="px-3.5 py-2 rounded-lg border border-sky-800 bg-sky-950/50 text-sky-200">{msg}</div>}

      {suggestions.length > 0 && (
        <div className="bg-slate-900 border border-sky-700/60 rounded-xl p-4 space-y-2.5">
          <div className="text-sm font-semibold text-sky-300">Proposed Clusters (Human-in-the-Loop Review)</div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {suggestions.map(s => (
              <div key={s.code} className={cx(INSET, 'space-y-2')}>
                <div className="flex items-center justify-between">
                  <span className="font-semibold">
                    {s.name}
                    {s.already_exists && <span className="ml-2 font-normal text-slate-400">adds to {s.code}</span>}
                  </span>
                  <span className="font-mono text-slate-400">{s.matching_review_ids.length} trace(s)</span>
                </div>
                <p className="text-slate-400">{s.definition}</p>
                {s.sample_notes.map((sn, idx) => (
                  <div key={idx} className="italic text-slate-300 border-l-2 border-slate-700 pl-2">"{sn}"</div>
                ))}
                <div className="flex justify-end gap-2 pt-1">
                  <button onClick={() => setSuggestions(prev => prev.filter(x => x.code !== s.code))} className="px-2.5 py-1 rounded border border-slate-700 text-slate-400">
                    Reject
                  </button>
                  <button onClick={() => handleAcceptSuggestion(s)} className="px-3 py-1 rounded bg-emerald-600 hover:bg-emerald-500 text-white font-medium">
                    Accept &amp; Tag
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* Left: Taxonomy Definitions */}
        <div className="lg:col-span-5 bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
          <h3 className="text-sm font-semibold">Emergent Failure Modes ({modes.length})</h3>
          <div className="space-y-2">
            {modes.map(m => (
              <div key={m.id} className={cx(INSET, 'flex items-start justify-between gap-2')}>
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold">{m.name}</span>
                    <span className={`px-1.5 py-0.5 rounded font-mono ${m.severity === 'blocker' ? 'bg-rose-950 text-rose-300 border border-rose-800' : 'bg-amber-950 text-amber-300 border border-amber-800'}`}>
                      {m.severity}
                    </span>
                  </div>
                  <div className="font-mono text-slate-500">{m.code}</div>
                  {m.definition && <div className="text-slate-400">{m.definition}</div>}
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span className="px-2 py-0.5 rounded bg-slate-800 font-mono font-semibold">{m.count ?? 0}</span>
                  <button onClick={async () => { await api.deleteFailureMode(m.id); await load(); }} className="text-slate-500 hover:text-rose-400">✕</button>
                </div>
              </div>
            ))}
          </div>

          <div className="pt-3 border-t border-slate-800 space-y-2">
            <div className="font-semibold">Create Custom Failure Mode</div>
            <input value={name} onChange={e => setName(e.target.value)} placeholder="Failure mode name (e.g. Miscounts return shots)" className={FIELD} />
            <div className="flex gap-2">
              <input value={code} onChange={e => setCode(e.target.value)} placeholder="CODE (optional)" className="w-36 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono" />
              <select value={severity} onChange={e => setSeverity(e.target.value as Severity)} className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5">
                <option value="blocker">Blocker (fails Blocker Pass-All)</option>
                <option value="tolerable">Tolerable (tracked separately)</option>
              </select>
            </div>
            <textarea rows={2} value={definition} onChange={e => setDefinition(e.target.value)} placeholder="Clear binary Pass/Fail definition..." className={FIELD} />
            <button onClick={handleAddMode} className="w-full py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white font-medium">
              Add Failure Mode
            </button>
          </div>
        </div>

        {/* Right: Open Coding Notes & Tagging */}
        <div className="lg:col-span-7 bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
          <h3 className="text-sm font-semibold">Open Coding Journals &amp; Trace Tagging ({notes.length})</h3>
          {notes.length === 0 ? (
            <div className="p-6 text-center text-slate-400">
              No Open Coding notes yet. Label traces and jot observations in the Open Coding &amp; Review tab first.
            </div>
          ) : (
            <div className="space-y-2.5 max-h-[600px] overflow-y-auto pr-1">
              {notes.map(n => (
                <div key={n.review_id} className={cx(INSET, 'space-y-2')}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold">{n.blind_alias}</span>
                      <span className={`px-1.5 py-0.5 rounded font-mono uppercase ${n.verdict === 'fail' ? 'bg-rose-950 text-rose-300' : n.verdict === 'pass' ? 'bg-emerald-950 text-emerald-300' : 'bg-slate-800 text-slate-400'}`}>
                        {n.verdict || 'unlabeled'}
                      </span>
                      {!n.code_eval_passed && (
                        <span className="px-1.5 py-0.5 rounded bg-rose-950/70 text-rose-300 font-mono">Code Eval FAIL</span>
                      )}
                      {n.non_model_issue && (
                        <span className="px-1.5 py-0.5 rounded bg-amber-950/70 text-amber-300">Non-Model Issue</span>
                      )}
                    </div>
                  </div>
                  <div className="text-slate-200">{n.open_coding_note || <span className="italic text-slate-500">(No journal text)</span>}</div>
                  {n.annotations?.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {n.annotations.map(a => (
                        <span key={a.id} className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
                          [{a.category}] "{a.selected_text.slice(0, 48)}"
                        </span>
                      ))}
                    </div>
                  )}
                  <div className="flex flex-wrap gap-1.5 pt-1 border-t border-slate-800/80">
                    {modes.map(m => {
                      const active = n.failure_mode_ids.includes(m.id);
                      return (
                        <button
                          key={m.id}
                          onClick={() => toggleAssign(n.review_id, n.failure_mode_ids, m.id)}
                          className={`px-2 py-0.5 rounded-full border transition ${
                            active
                              ? m.severity === 'blocker'
                                ? 'bg-rose-900/60 border-rose-500 text-rose-100'
                                : 'bg-amber-900/60 border-amber-500 text-amber-100'
                              : 'bg-slate-900 border-slate-700 text-slate-400 hover:border-slate-500'
                          }`}
                        >
                          {active ? '✓ ' : '+ '}{m.name}
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
