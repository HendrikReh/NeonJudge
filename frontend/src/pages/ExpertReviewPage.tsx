import React, { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api/client';
import { BackgammonBoardSVG } from '../components/board/BackgammonBoardSVG';
import { tokenizeBackgammonProse } from '../components/board/moveTokenParser';
import type { HoverInspect, ResponseReviewData, ReviewSessionDetail } from '../types';

interface Props {
  sessionId: number | null;
  onOpenAnalytics: () => void;
  onLabeledChange?: (sessionId: number, labeledTraces: number) => void;
}

const ANNO_CATEGORIES = [
  'Hallucinated Board',
  'Illegal Move',
  'Wrong Pip/Shot Math',
  'Score Blindness',
  'Generic Fluff',
  'Sharp Insight',
  'Clear Coaching',
];

export const ExpertReviewPage: React.FC<Props> = ({ sessionId, onOpenAnalytics, onLabeledChange }) => {
  const [session, setSession] = useState<ReviewSessionDetail | null>(null);
  const [itemIdx, setItemIdx] = useState(0);
  const [activeReviewId, setActiveReviewId] = useState<number | null>(null);
  const [layout, setLayout] = useState<'focus' | 'stack' | 'two-up'>('focus');
  const [triage, setTriage] = useState<'code_failed_first' | 'default' | 'unreviewed'>('code_failed_first');
  const [searchQ, setSearchQ] = useState('');

  // Board controls
  const [boardState, setBoardState] = useState<'before' | 'after'>('after');
  const [showArrows, setShowArrows] = useState(true);
  const [homeRight, setHomeRight] = useState(true);
  const [selectedCandIdx, setSelectedCandIdx] = useState(0);
  const [hoverInspect, setHoverInspect] = useState<HoverInspect | null>(null);

  // Collapsible drawers & modals
  const [openDetails, setOpenDetails] = useState<Record<number, boolean>>({});
  const [promptInspectReview, setPromptInspectReview] = useState<ResponseReviewData | null>(null);
  const [showRankModal, setShowRankModal] = useState(false);
  const [toast, setToast] = useState('');

  // Inline annotation popover state
  const [pendingAnno, setPendingAnno] = useState<{
    reviewId: number;
    text: string;
    x: number;
    y: number;
  } | null>(null);
  const [annoCat, setAnnoCat] = useState(ANNO_CATEGORIES[0]);
  const [annoComment, setAnnoComment] = useState('');

  const noteRefs = useRef<Record<number, HTMLTextAreaElement | null>>({});
  const pendingFocusNoteId = useRef<number | null>(null);

  const flash = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(''), 2400);
  };

  const loadSession = async () => {
    if (!sessionId) return;
    const data = await api.getSession(sessionId);
    setSession(data);
  };

  useEffect(() => {
    setItemIdx(0);
    setSelectedCandIdx(0);
    loadSession().catch(err => flash(String(err)));
  }, [sessionId]);

  const currentBlock = session?.items[itemIdx] ?? null;
  // Blind sessions freeze verdicts, concept checks and rankings once a position is revealed (server returns 409).
  const gradingLocked = !!session?.blind_mode && !!currentBlock?.revealed;
  const LOCKED_HINT = 'Locked after reveal: verdicts, concept checks and rankings are frozen. Notes and failure modes stay editable.';

  const filteredReviews = useMemo(() => {
    if (!currentBlock) return [];
    let list = [...currentBlock.reviews];
    if (triage === 'code_failed_first') {
      list.sort((a, b) => Number(a.code_eval_passed) - Number(b.code_eval_passed));
    } else if (triage === 'unreviewed') {
      list = list.filter(r => r.verdict === null);
    }
    if (searchQ.trim()) {
      const q = searchQ.toLowerCase();
      list = list.filter(
        r =>
          r.response_text.toLowerCase().includes(q) ||
          r.open_coding_note.toLowerCase().includes(q)
      );
    }
    return list;
  }, [currentBlock, triage, searchQ]);

  useEffect(() => {
    if (filteredReviews.length && !filteredReviews.some(r => r.review_id === activeReviewId)) {
      setActiveReviewId(filteredReviews[0].review_id);
    }
  }, [filteredReviews, activeReviewId]);

  const activeReview = filteredReviews.find(r => r.review_id === activeReviewId) || filteredReviews[0] || null;

  const patchReviewLocal = (updated: ResponseReviewData) => {
    setSession(prev => {
      if (!prev) return prev;
      const items = prev.items.map(blk => ({
        ...blk,
        reviews: blk.reviews.map(r => (r.review_id === updated.review_id ? updated : r)),
      }));
      const labeled = items.flatMap(b => b.reviews).filter(r => r.verdict !== null).length;
      return { ...prev, items, labeled_traces: labeled };
    });
  };

  useEffect(() => {
    if (session) {
      onLabeledChange?.(session.id, session.labeled_traces);
    }
  }, [session?.id, session?.labeled_traces]);

  const handleVerdict = async (rev: ResponseReviewData, verdict: 'pass' | 'fail') => {
    const next = rev.verdict === verdict ? '' : verdict;
    try {
      const updated = await api.updateReview(rev.review_id, { verdict: next });
      patchReviewLocal(updated);
    } catch (err) {
      flash(err instanceof Error ? err.message : String(err));
    }
  };

  const handleToggleFailureMode = async (rev: ResponseReviewData, fmId: number) => {
    const next = rev.failure_mode_ids.includes(fmId)
      ? rev.failure_mode_ids.filter(x => x !== fmId)
      : [...rev.failure_mode_ids, fmId];
    const updated = await api.updateReview(rev.review_id, { failure_mode_ids: next });
    patchReviewLocal(updated);
  };

  const handleToggleConcept = async (rev: ResponseReviewData, conceptId: string) => {
    const next = rev.checked_concepts.includes(conceptId)
      ? rev.checked_concepts.filter(x => x !== conceptId)
      : [...rev.checked_concepts, conceptId];
    try {
      const updated = await api.updateReview(rev.review_id, { checked_concepts: next });
      patchReviewLocal(updated);
    } catch (err) {
      flash(err instanceof Error ? err.message : String(err));
    }
  };

  const handleNoteBlur = async (rev: ResponseReviewData, val: string) => {
    const updated = await api.updateReview(rev.review_id, { open_coding_note: val });
    patchReviewLocal(updated);
  };

  const handleNonModelToggle = async (rev: ResponseReviewData, val: boolean) => {
    const updated = await api.updateReview(rev.review_id, { non_model_issue: val });
    patchReviewLocal(updated);
  };

  const handleSaveAnno = async () => {
    if (!pendingAnno) return;
    await api.addAnnotation(pendingAnno.reviewId, {
      selected_text: pendingAnno.text,
      category: annoCat,
      comment: annoComment.trim(),
    });
    setPendingAnno(null);
    setAnnoComment('');
    window.getSelection()?.removeAllRanges();
    await loadSession();
    flash(`Tagged span as "${annoCat}"`);
  };

  const handleRevealPosition = async () => {
    if (!session || !currentBlock) return;
    const unlabeled = currentBlock.reviews.filter(r => r.verdict === null).length;
    const warn = unlabeled > 0 ? `${unlabeled} response(s) here have no verdict yet. ` : '';
    if (!window.confirm(`${warn}Revealing locks verdicts, concept checks and rankings for this position. Reveal now?`)) return;
    try {
      await api.revealItem(session.id, currentBlock.item.id);
      await loadSession();
      flash('Model identities revealed for this position.');
    } catch (err) {
      flash(err instanceof Error ? err.message : String(err));
    }
  };

  const handleFinalizeSession = async () => {
    if (!session) return;
    const unlabeled = session.total_traces - session.labeled_traces;
    const warn = unlabeled > 0 ? `${unlabeled} trace(s) have no verdict yet. ` : '';
    if (session.blind_mode && !window.confirm(`${warn}Finalizing unblinds every position and locks verdicts, concept checks and rankings. Finalize now?`)) return;
    await api.finalizeSession(session.id);
    await loadSession();
    flash('Session finalized — all model identities unblinded.');
  };

  // Keyboard-first grading flow (Hamel: P/F/N/E keep reviewer in flow)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName || '';
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      const k = e.key.toLowerCase();
      if (k === 'p' && activeReview) {
        handleVerdict(activeReview, 'pass');
      } else if (k === 'f' && activeReview) {
        handleVerdict(activeReview, 'fail');
      } else if (k === 'b') {
        setBoardState('before');
      } else if (k === 'a') {
        setBoardState('after');
      } else if (k === 'v') {
        setShowArrows(s => !s);
      } else if (k === 'o') {
        setHomeRight(s => !s);
      } else if (k === 'r') {
        setShowRankModal(true);
      } else if ((k === 'n' || e.key === 'ArrowRight') && filteredReviews.length > 0) {
        const idx = filteredReviews.findIndex(r => r.review_id === activeReview?.review_id);
        setActiveReviewId(filteredReviews[(idx + 1) % filteredReviews.length].review_id);
      } else if (e.key === 'ArrowLeft' && filteredReviews.length > 0) {
        const idx = filteredReviews.findIndex(r => r.review_id === activeReview?.review_id);
        setActiveReviewId(filteredReviews[(idx - 1 + filteredReviews.length) % filteredReviews.length].review_id);
      } else if (k === 'e' && activeReview) {
        e.preventDefault();
        e.stopPropagation();
        pendingFocusNoteId.current = activeReview.review_id;
      } else if (e.key === 'Escape') {
        setPendingAnno(null);
        setPromptInspectReview(null);
        setShowRankModal(false);
      }
    };
    const onKeyUp = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === 'e' && pendingFocusNoteId.current !== null) {
        const targetId = pendingFocusNoteId.current;
        pendingFocusNoteId.current = null;
        noteRefs.current[targetId]?.focus();
      }
    };
    window.addEventListener('keydown', onKey);
    window.addEventListener('keyup', onKeyUp);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('keyup', onKeyUp);
    };
  }, [activeReview, filteredReviews]);

  if (!sessionId || !session || !currentBlock) {
    return (
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-10 text-center text-xs text-slate-400">
        No active review session. Seed the Demo Workspace or launch a Blinded Review Session from the Experiment Runner.
      </div>
    );
  }

  const pos = currentBlock.item.position;
  const cand = pos.candidates[selectedCandIdx] || pos.candidates[0];
  const displayBoard = boardState === 'after' && cand?.resulting_board ? cand.resulting_board : pos.board;
  const shownReviews =
    layout === 'focus'
      ? activeReview
        ? [activeReview]
        : []
      : layout === 'two-up'
      ? filteredReviews.slice(0, 2)
      : filteredReviews;

  return (
    <div className="space-y-3 text-xs">
      {/* Review Sub-Header */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl px-4 py-2.5 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold text-sm">{session.name}</span>
          <span className="px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 font-mono">
            Pos {itemIdx + 1}/{session.items.length}
          </span>
          <span className="px-2 py-0.5 rounded-full bg-sky-950/70 border border-sky-800 text-sky-200 font-mono">
            Labeled {session.labeled_traces}/{session.total_traces} (Open Coding target: {session.open_coding_target})
          </span>
          <span
            className={`px-2 py-0.5 rounded-full border font-medium ${
              currentBlock.revealed
                ? 'bg-emerald-950/60 border-emerald-700 text-emerald-300'
                : 'bg-amber-950/60 border-amber-700 text-amber-300'
            }`}
          >
            {currentBlock.revealed
              ? gradingLocked ? 'Unblinded · Grading Locked' : 'Unblinded'
              : session.reveal_policy === 'strict_blind'
              ? 'Strict Blind (Locked)'
              : 'Blinded (Per Position)'}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-700 bg-slate-950 p-0.5">
            <button disabled={itemIdx === 0} onClick={() => { setItemIdx(i => Math.max(0, i - 1)); setSelectedCandIdx(0); }} className="px-2 py-1 disabled:opacity-40">
              ← Prev Pos
            </button>
            <button disabled={itemIdx >= session.items.length - 1} onClick={() => { setItemIdx(i => Math.min(session.items.length - 1, i + 1)); setSelectedCandIdx(0); }} className="px-2 py-1 disabled:opacity-40">
              Next Pos →
            </button>
          </div>

          <div className="inline-flex rounded-lg border border-slate-700 bg-slate-950 p-0.5">
            {(['focus', 'stack', 'two-up'] as const).map(m => (
              <button
                key={m}
                onClick={() => setLayout(m)}
                className={`px-2.5 py-1 rounded-md font-medium capitalize ${
                  layout === m ? 'bg-sky-600 text-white' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {m}
              </button>
            ))}
          </div>

          <button onClick={() => setShowRankModal(true)} className="px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white font-medium">
            Rank &amp; Reveal (R)
          </button>
        </div>
      </div>

      {/* Main Split Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* LEFT STICKY BOARD + CANDIDATES + BINARY KEY CONCEPTS */}
        <section className="lg:col-span-5 lg:sticky lg:top-16 space-y-3">
          <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
            <div className="px-3.5 py-2 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="px-2 py-0.5 rounded bg-sky-950 text-sky-200 border border-sky-800 font-semibold">
                  {pos.match_length > 0 ? `${pos.away_player}a / ${pos.away_opp}a${pos.crawford ? ' Craw' : ''}` : 'Money'}
                </span>
                <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-700 font-mono">
                  Roll {pos.dice} · Cube {pos.cube_value}
                </span>
                <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-700 font-mono text-slate-400">
                  split:{currentBlock.item.dataset_split}
                </span>
              </div>
              <button
                onClick={() => { navigator.clipboard?.writeText(pos.xgid); flash(`Copied ${pos.xgid}`); }}
                className="px-2 py-0.5 rounded bg-slate-950 border border-slate-700 hover:border-sky-500 font-mono"
              >
                Copy XGID
              </button>
            </div>

            <div className="px-3.5 py-1.5 border-b border-slate-800 bg-slate-950/60 flex flex-wrap items-center justify-between gap-2">
              <div className="inline-flex rounded border border-slate-700 bg-slate-900 p-0.5">
                <button onClick={() => setBoardState('before')} className={`px-2 py-0.5 rounded font-medium ${boardState === 'before' ? 'bg-sky-600 text-white' : 'text-slate-400'}`}>
                  Before (B)
                </button>
                <button onClick={() => setBoardState('after')} className={`px-2 py-0.5 rounded font-medium ${boardState === 'after' ? 'bg-sky-600 text-white' : 'text-slate-400'}`}>
                  After (A)
                </button>
              </div>
              <div className="flex items-center gap-2">
                <label className="inline-flex items-center gap-1 cursor-pointer">
                  <input type="checkbox" checked={showArrows} onChange={e => setShowArrows(e.target.checked)} className="accent-sky-500" />
                  Arrows (V)
                </label>
                <button onClick={() => setHomeRight(h => !h)} className="px-2 py-0.5 rounded border border-slate-700 bg-slate-900">
                  Home: {homeRight ? 'Right' : 'Left'} (O)
                </button>
              </div>
            </div>

            <div className="px-3.5 py-1.5 border-b border-slate-800 bg-slate-950 text-slate-400">
              {hoverInspect ? (
                <span className={hoverInspect.type === 'illegal' ? 'text-rose-400 font-semibold' : 'text-sky-300 font-medium'}>
                  {hoverInspect.type === 'illegal'
                    ? `ILLEGAL MOVE (${hoverInspect.label}): ${hoverInspect.reason}`
                    : hoverInspect.type === 'move'
                    ? `${hoverInspect.reason}`
                    : `Inspecting ${hoverInspect.label}: You=${displayBoard.points[hoverInspect.point || 0] > 0 ? displayBoard.points[hoverInspect.point || 0] : 0}, Opp=${displayBoard.points[hoverInspect.point || 0] < 0 ? Math.abs(displayBoard.points[hoverInspect.point || 0]) : 0}`}
                </span>
              ) : (
                <span>Hover any move/point chip in the explanation to verify on board.</span>
              )}
            </div>

            <div className="p-3 bg-slate-950/50">
              <BackgammonBoardSVG
                board={displayBoard}
                dice={pos.dice}
                cubeValue={pos.cube_value}
                homeRight={homeRight}
                showArrows={showArrows}
                isAfterView={boardState === 'after'}
                arrows={cand?.steps || []}
                hoverInspect={hoverInspect}
              />
              <div className="mt-2 grid grid-cols-3 gap-2">
                <div className="px-2.5 py-1.5 rounded bg-slate-900 border border-slate-800 flex justify-between">
                  <span className="text-slate-400">You (Blue)</span>
                  <span className="font-mono font-semibold">{displayBoard.you_pips}</span>
                </div>
                <div className="px-2.5 py-1.5 rounded bg-slate-900 border border-slate-800 flex justify-between">
                  <span className="text-slate-400">Pip Diff</span>
                  <span className="font-mono font-semibold">{displayBoard.pip_diff >= 0 ? `+${displayBoard.pip_diff}` : displayBoard.pip_diff}</span>
                </div>
                <div className="px-2.5 py-1.5 rounded bg-slate-900 border border-slate-800 flex justify-between">
                  <span className="text-slate-400">Opp (Ivory)</span>
                  <span className="font-mono font-semibold">{displayBoard.opp_pips}</span>
                </div>
              </div>
            </div>
          </div>

          {/* Clickable Engine Candidate Reference */}
          <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
            <div className="px-3.5 py-2 border-b border-slate-800 font-semibold flex justify-between">
              <span>Candidate Moves ({pos.analysis_source}) · Click to preview</span>
              <span className="font-mono text-sky-400">Target: {currentBlock.item.target_move}</span>
            </div>
            <table className="w-full text-left border-collapse">
              <tbody>
                {pos.candidates.map((c, idx) => (
                  <tr
                    key={idx}
                    onClick={() => { setSelectedCandIdx(idx); setBoardState('after'); }}
                    className={`cursor-pointer border-b border-slate-800/70 transition ${
                      idx === selectedCandIdx ? 'bg-sky-950/60 font-semibold' : 'hover:bg-slate-800/50'
                    }`}
                  >
                    <td className="py-1.5 px-3 font-mono">{c.rank}. {c.move}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{c.equity !== null ? `${c.equity >= 0 ? '+' : ''}${c.equity.toFixed(3)}` : '—'}</td>
                    <td className="py-1.5 px-2 text-right font-mono text-slate-400">{c.diff !== null ? c.diff.toFixed(3) : ''}</td>
                    <td className="py-1.5 px-3 text-right font-mono text-slate-400">
                      {c.win_pct !== null ? `${c.win_pct}/${c.gammon_pct}/${c.bg_pct}` : ''}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Binary Key Concept Sub-Checks (optional, Hamel binary decomposition) */}
          {currentBlock.item.gold_checklist.length > 0 && activeReview && (
            <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
              <div className="px-3.5 py-2 border-b border-slate-800 flex justify-between items-center">
                <span className="font-semibold">
                  Binary Sub-Checks · {activeReview.revealed ? activeReview.model_id : activeReview.blind_alias}
                </span>
                <span className="font-mono text-emerald-400">
                  {activeReview.checked_concepts.length}/{currentBlock.item.gold_checklist.length}
                </span>
              </div>
              <div className="p-2.5 space-y-1.5">
                {currentBlock.item.gold_checklist.map(gc => {
                  const checked = activeReview.checked_concepts.includes(gc.id);
                  return (
                    <label
                      key={gc.id}
                      className={`flex items-start gap-2 p-2 rounded-lg border cursor-pointer ${
                        checked ? 'border-emerald-700 bg-emerald-950/30' : 'border-slate-800 bg-slate-950/60'
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => handleToggleConcept(activeReview, gc.id)}
                        disabled={gradingLocked}
                        title={gradingLocked ? LOCKED_HINT : undefined}
                        className="mt-0.5 accent-emerald-500"
                      />
                      <span>{gc.text}</span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}
        </section>

        {/* RIGHT: TRIAGE QUEUE + BLINDED BINARY TRACE CARDS */}
        <section className="lg:col-span-7 space-y-3">
          {/* Triage Filter & Search Bar */}
          <div className="bg-slate-900 border border-slate-800 rounded-xl px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {filteredReviews.map(r => {
                const on = r.review_id === activeReview?.review_id;
                const dot = r.verdict === 'pass' ? 'bg-emerald-400' : r.verdict === 'fail' ? 'bg-rose-400' : 'bg-slate-600';
                return (
                  <button
                    key={r.review_id}
                    onClick={() => setActiveReviewId(r.review_id)}
                    className={`px-2.5 py-1 rounded-lg border font-medium flex items-center gap-1.5 transition ${
                      on ? 'bg-sky-600 border-sky-500 text-white' : 'bg-slate-950 border-slate-700 text-slate-200'
                    }`}
                  >
                    <span className={`w-2 h-2 rounded-full ${dot}`} />
                    <span>{r.revealed ? r.model_id : r.blind_alias}</span>
                    {!r.code_eval_passed && (
                      <span className="px-1 rounded bg-rose-900 text-rose-200 font-mono">!</span>
                    )}
                  </button>
                );
              })}
            </div>
            <div className="flex items-center gap-2">
              <select
                value={triage}
                onChange={e => setTriage(e.target.value as any)}
                className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1"
              >
                <option value="code_failed_first">Sort: Code-Eval Failed First</option>
                <option value="default">Sort: Blinded Order</option>
                <option value="unreviewed">Filter: Unreviewed Only</option>
              </select>
              <input
                value={searchQ}
                onChange={e => setSearchQ(e.target.value)}
                placeholder="Search prose/notes..."
                className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 w-40"
              />
            </div>
          </div>

          {/* Cards */}
          <div className={layout === 'two-up' ? 'grid grid-cols-1 xl:grid-cols-2 gap-3' : 'space-y-4'}>
            {shownReviews.map(rev => {
              const segments = rev.response_text
                ? tokenizeBackgammonProse(rev.response_text, rev.move_spans)
                : tokenizeBackgammonProse('(Empty response)');
              const detailsExpanded = !!openDetails[rev.review_id];
              return (
                <article
                  key={rev.review_id}
                  onClick={() => setActiveReviewId(rev.review_id)}
                  className={`bg-slate-900 border rounded-xl overflow-hidden ${
                    activeReview?.review_id === rev.review_id && layout !== 'focus'
                      ? 'border-sky-500'
                      : 'border-slate-800'
                  }`}
                >
                  {/* Card Header: Blind Alias + Code Eval Badge + Binary PASS/FAIL */}
                  <div className="px-4 py-2.5 border-b border-slate-800 bg-slate-950/60 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-semibold">
                        {rev.revealed ? `${rev.model_id} (${rev.model_provider})` : rev.blind_alias}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded font-mono font-semibold ${
                          rev.code_eval_passed
                            ? 'bg-emerald-950 text-emerald-300 border border-emerald-800'
                            : 'bg-rose-950 text-rose-300 border border-rose-800'
                        }`}
                      >
                        Code Evals: {rev.code_eval_passed ? 'PASS' : `FAIL (${rev.code_eval?.failed_count || 1})`}
                      </span>
                      {rev.revealed && (
                        <span className="font-mono text-slate-400">
                          {rev.prompt_mode} · {rev.board_rep} · {rev.tokens_per_sec} tok/s · ${rev.cost_usd?.toFixed(3)}
                        </span>
                      )}
                    </div>

                    <div className="flex items-center gap-1.5">
                      <button
                        onClick={e => { e.stopPropagation(); handleVerdict(rev, 'pass'); }}
                        disabled={gradingLocked}
                        title={gradingLocked ? LOCKED_HINT : undefined}
                        className={`px-3 py-1 rounded-lg border font-semibold transition disabled:opacity-50 disabled:cursor-not-allowed ${
                          rev.verdict === 'pass'
                            ? 'bg-emerald-600/30 border-emerald-500 text-emerald-200'
                            : 'bg-slate-950 border-slate-700 text-slate-300 hover:border-emerald-500'
                        }`}
                      >
                        ✓ PASS (P)
                      </button>
                      <button
                        onClick={e => { e.stopPropagation(); handleVerdict(rev, 'fail'); }}
                        disabled={gradingLocked}
                        title={gradingLocked ? LOCKED_HINT : undefined}
                        className={`px-3 py-1 rounded-lg border font-semibold transition disabled:opacity-50 disabled:cursor-not-allowed ${
                          rev.verdict === 'fail'
                            ? 'bg-rose-600/30 border-rose-500 text-rose-200'
                            : 'bg-slate-950 border-slate-700 text-slate-300 hover:border-rose-500'
                        }`}
                      >
                        ✕ FAIL (F)
                      </button>
                    </div>
                  </div>

                  <div className="p-4 space-y-3">
                    {rev.error_message && (
                      <div className="px-3 py-2 rounded-lg bg-rose-950/60 border border-rose-800 text-rose-200 text-xs font-mono">
                        Provider error: {rev.error_message}
                      </div>
                    )}
                    {!rev.error_message && !rev.response_text?.trim() && (
                      <div className="px-3 py-2 rounded-lg bg-amber-950/50 border border-amber-800 text-amber-200 text-xs">
                        {rev.thinking_trace ? (
                          <>Empty final response — the model spent its <span className="font-mono">max_tokens</span> budget inside the hidden thinking trace (open Trace Details below or raise Max Tokens in Experiment Runner).</>
                        ) : (
                          'Empty final response — the model emitted no visible answer.'
                        )}
                      </div>
                    )}
                    {/* Prose with Cross-Highlighting + Inline Text Selection */}
                    <div
                      onMouseUp={e => {
                        const sel = window.getSelection()?.toString().trim() || '';
                        if (sel.length < 4) return;
                        setPendingAnno({
                          reviewId: rev.review_id,
                          text: sel,
                          x: Math.min(window.innerWidth - 310, Math.max(16, e.clientX - 100)),
                          y: Math.min(window.innerHeight - 250, Math.max(16, e.clientY + 12)),
                        });
                      }}
                      className="p-3.5 rounded-lg bg-slate-950 border border-slate-800 text-sm leading-relaxed whitespace-pre-wrap"
                    >
                      {segments.map((seg, i) =>
                        seg.kind === 'token' && seg.inspect ? (
                          <span
                            key={i}
                            onMouseEnter={() => setHoverInspect(seg.inspect!)}
                            onMouseLeave={() => setHoverInspect(null)}
                            className={`bg-token-chip ${seg.inspect.type === 'illegal' ? 'illegal' : ''}`}
                          >
                            {seg.text}
                          </span>
                        ) : (
                          <React.Fragment key={i}>{seg.text}</React.Fragment>
                        )
                      )}
                    </div>

                    {/* Inline Span Annotations */}
                    {rev.annotations.length > 0 && (
                      <div className="space-y-1.5">
                        <div className="font-semibold text-slate-400">Inline Span Evidence ({rev.annotations.length})</div>
                        {rev.annotations.map(a => (
                          <div key={a.id} className="flex items-start justify-between gap-2 p-2 rounded-lg bg-slate-950 border border-slate-800">
                            <div>
                              <span className="px-1.5 py-0.5 rounded bg-slate-800 font-semibold mr-1.5">{a.category}</span>
                              <span className="italic text-slate-300">"{a.selected_text}"</span>
                              {a.comment && <div className="text-slate-400 mt-0.5">{a.comment}</div>}
                            </div>
                            <button
                              onClick={async () => { await api.deleteAnnotation(a.id); await loadSession(); }}
                              className="text-slate-500 hover:text-rose-400"
                            >
                              ✕
                            </button>
                          </div>
                        ))}
                      </div>
                    )}

                    {/* Collapsible Trace Details (Hamel: keep full trace accessible but collapsed!) */}
                    <div className="rounded-lg border border-slate-800 overflow-hidden">
                      <div className="px-3 py-1.5 bg-slate-950/70 flex items-center justify-between">
                        <button
                          onClick={() => setOpenDetails(prev => ({ ...prev, [rev.review_id]: !detailsExpanded }))}
                          className="font-medium text-slate-300 hover:text-white"
                        >
                          {detailsExpanded ? '▾ Hide' : '▸ Expand'} Trace Details (Code Assertions + Thinking Trace)
                        </button>
                        <button
                          onClick={() => setPromptInspectReview(rev)}
                          disabled={!rev.revealed}
                          title={rev.revealed ? undefined : 'Hidden until reveal: the LLM input shows prompt mode and board format.'}
                          className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                          Inspect LLM Input
                        </button>
                      </div>
                      {detailsExpanded && (
                        <div className="p-3 bg-slate-950 space-y-2 border-t border-slate-800">
                          {(rev.code_eval?.checks || []).map(chk => (
                            <div key={chk.id} className="flex items-start gap-2">
                              <span className={`font-mono font-bold ${chk.passed ? 'text-emerald-400' : 'text-rose-400'}`}>
                                [{chk.passed ? 'PASS' : 'FAIL'}]
                              </span>
                              <div>
                                <span className="font-mono text-slate-200">{chk.id}</span> —{' '}
                                <span className="text-slate-400">{chk.details}</span>
                              </div>
                            </div>
                          ))}
                          {!rev.revealed && (
                            <div className="pt-2 border-t border-slate-800 text-slate-500 italic">
                              Thinking trace, LLM input and telemetry are hidden until this position is revealed.
                            </div>
                          )}
                          {rev.thinking_trace && (
                            <div className="pt-2 border-t border-slate-800 font-mono text-slate-400 whitespace-pre-wrap">
                              <div className="font-sans font-semibold text-slate-300 mb-1">Hidden Thinking Trace</div>
                              {rev.thinking_trace}
                            </div>
                          )}
                        </div>
                      )}
                    </div>

                    {/* Open Coding Journal (Hamel Stage 1) */}
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between">
                        <label className="font-semibold">Open Coding Journal (first/primary failure or nuance) [E]</label>
                        <label className="inline-flex items-center gap-1.5 text-slate-400 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={rev.non_model_issue}
                            onChange={e => handleNonModelToggle(rev, e.target.checked)}
                            className="accent-amber-500"
                          />
                          Non-model / prompt issue
                        </label>
                      </div>
                      <textarea
                        ref={el => { noteRefs.current[rev.review_id] = el; }}
                        rows={2}
                        defaultValue={rev.open_coding_note}
                        onBlur={e => handleNoteBlur(rev, e.target.value)}
                        placeholder="Journal what looks wrong (or great) from a backgammon coach's perspective. Select text above to tag exact spans."
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs focus:outline-none focus:border-sky-500"
                      />
                    </div>

                    {/* Emergent Failure Taxonomy Pills (Hamel Stage 2 Axial Coding) */}
                    <div className="space-y-1.5">
                      <div className="font-semibold text-slate-300">
                        Emergent Failure Modes <span className="font-normal text-slate-500">(defined in Axial Coding Studio)</span>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {session.failure_modes.map(fm => {
                          const active = rev.failure_mode_ids.includes(fm.id);
                          return (
                            <button
                              key={fm.id}
                              onClick={() => handleToggleFailureMode(rev, fm.id)}
                              className={`px-2.5 py-1 rounded-full border font-medium transition ${
                                active
                                  ? fm.severity === 'blocker'
                                    ? 'bg-rose-900/60 border-rose-500 text-rose-100'
                                    : 'bg-amber-900/60 border-amber-500 text-amber-100'
                                  : 'bg-slate-950 border-slate-700 text-slate-400 hover:border-slate-500'
                              }`}
                            >
                              {active ? '✓ ' : ''}{fm.name} ({fm.severity})
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        </section>
      </div>

      {/* Inline Annotation Popover */}
      {pendingAnno && (
        <div
          style={{ left: pendingAnno.x, top: pendingAnno.y }}
          className="fixed z-50 w-72 bg-slate-900 border border-sky-500 rounded-xl shadow-2xl p-3 space-y-2 text-xs"
        >
          <div className="flex justify-between font-semibold">
            <span>Annotate Selected Span</span>
            <button onClick={() => setPendingAnno(null)} className="text-slate-400">✕</button>
          </div>
          <div className="p-2 rounded bg-slate-950 border border-slate-800 italic text-slate-300 line-clamp-2">
            "{pendingAnno.text}"
          </div>
          <select value={annoCat} onChange={e => setAnnoCat(e.target.value)} className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5">
            {ANNO_CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
          </select>
          <input value={annoComment} onChange={e => setAnnoComment(e.target.value)} placeholder="Optional note..." className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5" />
          <div className="flex justify-end gap-2">
            <button onClick={() => setPendingAnno(null)} className="px-2.5 py-1 rounded border border-slate-700">Cancel</button>
            <button onClick={handleSaveAnno} className="px-3 py-1 rounded bg-sky-600 text-white font-medium">Save Tag</button>
          </div>
        </div>
      )}

      {/* LLM Input Payload Modal */}
      {promptInspectReview && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-xl max-w-2xl w-full max-h-[85vh] flex flex-col overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex justify-between items-center">
              <h3 className="text-sm font-semibold">Exact LLM Input Payload ({promptInspectReview.blind_alias})</h3>
              <button onClick={() => setPromptInspectReview(null)} className="px-2.5 py-1 rounded border border-slate-700">Close</button>
            </div>
            <div className="p-4 overflow-y-auto space-y-3">
              {promptInspectReview.rendered_image_url && (
                <img src={promptInspectReview.rendered_image_url} alt="Vision board input" className="w-full rounded-lg border border-slate-700" />
              )}
              <pre className="text-xs font-mono whitespace-pre-wrap p-3 rounded-lg bg-slate-950 border border-slate-800">
                {promptInspectReview.rendered_prompt_text ?? 'Hidden until this position is revealed.'}
              </pre>
            </div>
          </div>
        </div>
      )}

      {/* Per-Position Rank & Reveal Modal */}
      {showRankModal && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-xl max-w-2xl w-full max-h-[85vh] flex flex-col overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex justify-between items-center">
              <h3 className="text-sm font-semibold">Per-Position Ranking &amp; Unblinding (Pos {itemIdx + 1})</h3>
              <button onClick={() => setShowRankModal(false)} className="px-2.5 py-1 rounded border border-slate-700">Close</button>
            </div>
            <div className="p-4 overflow-y-auto space-y-3">
              {currentBlock.reviews.map(r => (
                <div key={r.review_id} className="p-3 rounded-lg bg-slate-950 border border-slate-800 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="font-semibold">{r.revealed ? `${r.model_id} (${r.model_provider})` : r.blind_alias}</div>
                    <div className="text-slate-400 font-mono">
                      Human: {r.verdict || 'unlabeled'} · Code: {r.code_eval_passed ? 'PASS' : 'FAIL'} · Failures: {r.failure_mode_ids.length}
                    </div>
                  </div>
                  <div className="flex gap-1">
                    {Array.from({ length: currentBlock.reviews.length }, (_, i) => i + 1).map(rk => (
                      <button
                        key={rk}
                        disabled={gradingLocked}
                        title={gradingLocked ? LOCKED_HINT : undefined}
                        onClick={async () => {
                          try {
                            await api.saveRankings(session.id, currentBlock.item.id, [{ review_id: r.review_id, rank_order: rk }]);
                            await loadSession();
                          } catch (err) {
                            flash(err instanceof Error ? err.message : String(err));
                          }
                        }}
                        className={`px-2.5 py-1 rounded border font-mono disabled:opacity-50 disabled:cursor-not-allowed ${
                          r.rank_order === rk ? 'bg-sky-600 border-sky-500 text-white' : 'bg-slate-900 border-slate-700'
                        }`}
                      >
                        #{rk}
                      </button>
                    ))}
                  </div>
                </div>
              ))}

              <div className="pt-3 border-t border-slate-800 flex flex-wrap items-center justify-between gap-2">
                <button onClick={() => { setShowRankModal(false); onOpenAnalytics(); }} className="px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-950 hover:border-sky-500">
                  Open Pass-All &amp; TPR/TNR Analytics →
                </button>
                <div className="flex gap-2">
                  {session.reveal_policy === 'per_position' && !currentBlock.revealed && (
                    <button onClick={handleRevealPosition} className="px-3.5 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white font-medium">
                      Reveal This Position
                    </button>
                  )}
                  {session.status !== 'finalized' && (
                    <button onClick={handleFinalizeSession} className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-medium">
                      Finalize &amp; Unblind Session
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {toast && (
        <div className="fixed bottom-4 right-4 z-50 px-3.5 py-2 rounded-lg bg-sky-600 text-white text-xs font-medium shadow-xl">
          {toast}
        </div>
      )}
    </div>
  );
};
