import React, { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api/client';
import { BoardPanel, type BoardView } from '../components/review/BoardPanel';
import {
  ANNO_CATEGORIES,
  AnnotationPopover,
  type PendingAnnotation,
  PromptInspectModal,
  RankRevealModal,
} from '../components/review/ReviewDialogs';
import { ResponseCard } from '../components/review/ResponseCard';
import {
  type ProseRenderMode,
  ReviewHeader,
  type ReviewLayout,
  ReviewQueueBar,
  type Triage,
} from '../components/review/ReviewToolbars';
import { useReviewSession } from '../components/review/useReviewSession';
import { useReviewShortcuts } from '../components/review/useReviewShortcuts';
import type { HoverInspect, ResponseReviewData } from '../types';

interface Props {
  sessionId: number | null;
  onOpenAnalytics: () => void;
  onLabeledChange?: (sessionId: number, labeledTraces: number) => void;
}

export const ExpertReviewPage: React.FC<Props> = ({ sessionId, onOpenAnalytics, onLabeledChange }) => {
  const review = useReviewSession(sessionId, onLabeledChange);
  const { session, flash, runAndPatch, runAndReload } = review;

  const [itemIdx, setItemIdx] = useState(0);
  const [activeReviewId, setActiveReviewId] = useState<number | null>(null);
  const [layout, setLayout] = useState<ReviewLayout>('focus');
  const [renderMode, setRenderMode] = useState<ProseRenderMode>('rendered');
  const [triage, setTriage] = useState<Triage>('code_failed_first');
  const [searchQ, setSearchQ] = useState('');

  // Board controls
  const [boardView, setBoardView] = useState<BoardView>('after');
  const [showArrows, setShowArrows] = useState(true);
  const [homeRight, setHomeRight] = useState(true);
  const [selectedCandIdx, setSelectedCandIdx] = useState(0);
  const [hoverInspect, setHoverInspect] = useState<HoverInspect | null>(null);

  // Collapsible drawers, popover & modals
  const [openDetails, setOpenDetails] = useState<Record<number, boolean>>({});
  const [promptInspectReview, setPromptInspectReview] = useState<ResponseReviewData | null>(null);
  const [showRankModal, setShowRankModal] = useState(false);
  const [pendingAnno, setPendingAnno] = useState<PendingAnnotation | null>(null);
  const lastAnnoCategory = useRef(ANNO_CATEGORIES[0]);
  const noteRefs = useRef<Record<number, HTMLTextAreaElement | null>>({});

  useEffect(() => {
    setItemIdx(0);
    setSelectedCandIdx(0);
  }, [sessionId]);

  const currentBlock = session?.items[itemIdx] ?? null;
  // Blind sessions freeze verdicts, concept checks and rankings once a position is revealed (server returns 409).
  const gradingLocked = !!session?.blind_mode && !!currentBlock?.revealed;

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
      list = list.filter(r => r.response_text.toLowerCase().includes(q) || r.open_coding_note.toLowerCase().includes(q));
    }
    return list;
  }, [currentBlock, triage, searchQ]);

  useEffect(() => {
    if (filteredReviews.length && !filteredReviews.some(r => r.review_id === activeReviewId)) {
      setActiveReviewId(filteredReviews[0].review_id);
    }
  }, [filteredReviews, activeReviewId]);

  const activeReview = filteredReviews.find(r => r.review_id === activeReviewId) || filteredReviews[0] || null;

  const handleReveal = () => {
    if (!session || !currentBlock) return;
    const unlabeled = currentBlock.reviews.filter(r => r.verdict === null).length;
    const warn = unlabeled > 0 ? `${unlabeled} response(s) here have no verdict yet. ` : '';
    if (!window.confirm(`${warn}Revealing locks verdicts, concept checks and rankings for this position. Reveal now?`)) return;
    runAndReload(() => api.revealItem(session.id, currentBlock.item.id), 'Model identities revealed for this position.');
  };

  const handleFinalize = () => {
    if (!session) return;
    const unlabeled = session.total_traces - session.labeled_traces;
    const warn = unlabeled > 0 ? `${unlabeled} trace(s) have no verdict yet. ` : '';
    if (session.blind_mode && !window.confirm(`${warn}Finalizing unblinds every position and locks verdicts, concept checks and rankings. Finalize now?`)) return;
    runAndReload(() => api.finalizeSession(session.id), 'Session finalized — all model identities unblinded.');
  };

  const handleSaveAnno = (category: string, comment: string) => {
    if (!pendingAnno) return;
    const reviewId = pendingAnno.reviewId;
    const selected = pendingAnno.text;
    setPendingAnno(null);
    window.getSelection()?.removeAllRanges();
    runAndPatch(async () => [await api.addAnnotation(reviewId, { selected_text: selected, category, comment })], `Tagged span as "${category}"`);
  };

  useReviewShortcuts({
    activeReview,
    queue: filteredReviews,
    onVerdict: review.setVerdict,
    onActivate: setActiveReviewId,
    onBoardView: setBoardView,
    onToggleArrows: () => setShowArrows(s => !s),
    onToggleHome: () => setHomeRight(s => !s),
    onOpenRank: () => setShowRankModal(true),
    onEscape: () => {
      setPendingAnno(null);
      setPromptInspectReview(null);
      setShowRankModal(false);
    },
    focusNote: id => noteRefs.current[id]?.focus(),
  });

  if (!sessionId || !session || !currentBlock) {
    return (
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-10 text-center text-xs text-slate-400">
        No active review session. Seed the Demo Workspace or launch a Blinded Review Session from the Experiment Runner.
      </div>
    );
  }

  const shownReviews =
    layout === 'focus' ? (activeReview ? [activeReview] : []) : layout === 'two-up' ? filteredReviews.slice(0, 2) : filteredReviews;

  return (
    <div className="space-y-3 text-xs">
      <ReviewHeader
        session={session}
        block={currentBlock}
        itemIdx={itemIdx}
        gradingLocked={gradingLocked}
        onPosition={idx => {
          setItemIdx(Math.max(0, Math.min(session.items.length - 1, idx)));
          setSelectedCandIdx(0);
        }}
        layout={layout}
        onLayout={setLayout}
        renderMode={renderMode}
        onRenderMode={setRenderMode}
        onOpenRank={() => setShowRankModal(true)}
      />

      {/* Main Split Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <BoardPanel
          item={currentBlock.item}
          boardView={boardView}
          onBoardView={setBoardView}
          showArrows={showArrows}
          onShowArrows={setShowArrows}
          homeRight={homeRight}
          onToggleHome={() => setHomeRight(h => !h)}
          selectedCandIdx={selectedCandIdx}
          onSelectCandidate={idx => {
            setSelectedCandIdx(idx);
            setBoardView('after');
          }}
          hoverInspect={hoverInspect}
          activeReview={activeReview}
          gradingLocked={gradingLocked}
          onToggleConcept={review.toggleConcept}
          onCopyXgid={xgid => {
            navigator.clipboard?.writeText(xgid);
            flash(`Copied ${xgid}`);
          }}
        />

        {/* RIGHT: TRIAGE QUEUE + BLINDED BINARY TRACE CARDS */}
        <section className="lg:col-span-7 space-y-3">
          <ReviewQueueBar
            reviews={filteredReviews}
            activeReviewId={activeReview?.review_id}
            onActivate={setActiveReviewId}
            triage={triage}
            onTriage={setTriage}
            searchQ={searchQ}
            onSearch={setSearchQ}
          />

          <div className={layout === 'two-up' ? 'grid grid-cols-1 xl:grid-cols-2 gap-3' : 'space-y-4'}>
            {shownReviews.map(rev => (
              <ResponseCard
                key={rev.review_id}
                rev={rev}
                renderMode={renderMode}
                highlighted={activeReview?.review_id === rev.review_id && layout !== 'focus'}
                gradingLocked={gradingLocked}
                failureModes={session.failure_modes}
                detailsExpanded={!!openDetails[rev.review_id]}
                onToggleDetails={() => setOpenDetails(prev => ({ ...prev, [rev.review_id]: !prev[rev.review_id] }))}
                onActivate={() => setActiveReviewId(rev.review_id)}
                onVerdict={verdict => review.setVerdict(rev, verdict)}
                onHover={setHoverInspect}
                onSelectSpan={(text, clientX, clientY) =>
                  setPendingAnno({
                    reviewId: rev.review_id,
                    text,
                    x: Math.min(window.innerWidth - 310, Math.max(16, clientX - 100)),
                    y: Math.min(window.innerHeight - 250, Math.max(16, clientY + 12)),
                  })
                }
                onDeleteAnnotation={id => runAndPatch(async () => [await api.deleteAnnotation(id)])}
                onInspectPrompt={() => setPromptInspectReview(rev)}
                onNoteBlur={note => review.saveNote(rev, note)}
                onNonModelIssue={value => review.setNonModelIssue(rev, value)}
                onToggleFailureMode={fmId => review.toggleFailureMode(rev, fmId)}
                noteRef={el => {
                  noteRefs.current[rev.review_id] = el;
                }}
              />
            ))}
          </div>
        </section>
      </div>

      {pendingAnno && (
        <AnnotationPopover
          pending={pendingAnno}
          initialCategory={lastAnnoCategory.current}
          onCategoryChange={c => {
            lastAnnoCategory.current = c;
          }}
          onCancel={() => setPendingAnno(null)}
          onSave={handleSaveAnno}
        />
      )}

      {promptInspectReview && <PromptInspectModal review={promptInspectReview} onClose={() => setPromptInspectReview(null)} />}

      {showRankModal && (
        <RankRevealModal
          session={session}
          block={currentBlock}
          positionNumber={itemIdx + 1}
          gradingLocked={gradingLocked}
          onClose={() => setShowRankModal(false)}
          onRank={(reviewId, rank) =>
            runAndPatch(async () => {
              const ranking = [{ review_id: reviewId, rank_order: rank }];
              return (await api.saveRankings(session.id, currentBlock.item.id, ranking)).reviews;
            })
          }
          onOpenAnalytics={() => {
            setShowRankModal(false);
            onOpenAnalytics();
          }}
          onReveal={handleReveal}
          onFinalize={handleFinalize}
        />
      )}

      {review.toast && (
        <div className="fixed bottom-4 right-4 z-50 px-3.5 py-2 rounded-lg bg-sky-600 text-white text-xs font-medium shadow-xl">
          {review.toast}
        </div>
      )}
    </div>
  );
};
