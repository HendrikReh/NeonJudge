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
import { type ProseRenderMode, ReviewHeader, type ReviewLayout, ReviewQueueBar } from '../components/review/ReviewToolbars';
import { firstOpenPosition, nextUngraded, type ReviewSort, sortReviews } from '../components/review/reviewState';
import { useReviewSession } from '../components/review/useReviewSession';
import { useReviewShortcuts } from '../components/review/useReviewShortcuts';
import { Button, Card, EmptyState, Notice, useConfirm } from '../components/ui/primitives';
import { useNotify } from '../components/ui/toast';
import type { Page } from '../route';
import type { HoverInspect, ResponseReviewData } from '../types';
import { plural } from '../utils/labels';

interface Props {
  sessionId: number;
  /** From 1; null opens the first position that still needs grading. */
  position: number | null;
  onPosition: (position: number) => void;
  onOpenPage: (page: Page) => void;
  onLabeledChange?: (sessionId: number, labeledTraces: number) => void;
  onFinalized: () => Promise<void>;
}

export const ExpertReviewPage: React.FC<Props> = ({ sessionId, position, onPosition, onOpenPage, onLabeledChange, onFinalized }) => {
  const review = useReviewSession(sessionId, onLabeledChange);
  const { session, runAndPatch, runAndReload } = review;
  const notify = useNotify();
  const { confirm, dialog: confirmDialog } = useConfirm();

  const [activeReviewId, setActiveReviewId] = useState<number | null>(null);
  const [layout, setLayout] = useState<ReviewLayout>('focus');
  const [renderMode, setRenderMode] = useState<ProseRenderMode>('rendered');
  const [sort, setSort] = useState<ReviewSort>('failed_checks_first');
  const [ungradedOnly, setUngradedOnly] = useState(false);
  const [searchQ, setSearchQ] = useState('');

  // Board controls
  const [boardView, setBoardView] = useState<BoardView>('after');
  const [showArrows, setShowArrows] = useState(true);
  const [homeRight, setHomeRight] = useState(true);
  const [selectedCandIdx, setSelectedCandIdx] = useState(0);
  const [hoverInspect, setHoverInspect] = useState<HoverInspect | null>(null);

  // Popover & dialogs
  const [promptInspectReview, setPromptInspectReview] = useState<ResponseReviewData | null>(null);
  const [showRankModal, setShowRankModal] = useState(false);
  const [pendingAnno, setPendingAnno] = useState<PendingAnnotation | null>(null);
  const lastAnnoCategory = useRef(ANNO_CATEGORIES[0]);
  const noteRefs = useRef<Record<number, HTMLTextAreaElement | null>>({});

  const lastIdx = (session?.items.length ?? 1) - 1;
  const itemIdx = session ? Math.min(lastIdx, position !== null ? position - 1 : firstOpenPosition(session.items)) : 0;
  // Pin the starting position, so grading its last response does not move the reviewer on.
  useEffect(() => {
    if (session && position === null) onPosition(itemIdx + 1);
  }, [session, position, itemIdx, onPosition]);

  const currentBlock = session?.items[itemIdx] ?? null;
  // Blind sessions freeze verdicts, concept checks and rankings once a position is revealed (server returns 409).
  const gradingLocked = !!session?.blind_mode && !!currentBlock?.revealed;

  const goTo = (idx: number, reviewId: number | null = null) => {
    if (idx < 0 || idx > lastIdx) return;
    setSelectedCandIdx(0);
    setHoverInspect(null);
    setPendingAnno(null);
    setActiveReviewId(reviewId);
    if (idx !== itemIdx) onPosition(idx + 1);
  };

  const filteredReviews = useMemo(() => {
    let list = sortReviews(currentBlock?.reviews ?? [], sort);
    // The response being graded stays until the reviewer moves on, instead of vanishing on the verdict.
    if (ungradedOnly) list = list.filter(r => r.verdict === null || r.review_id === activeReviewId);
    const q = searchQ.trim().toLowerCase();
    if (q) list = list.filter(r => r.response_text.toLowerCase().includes(q) || r.open_coding_note.toLowerCase().includes(q));
    return list;
  }, [currentBlock, sort, ungradedOnly, searchQ, activeReviewId]);

  const activeReview = filteredReviews.find(r => r.review_id === activeReviewId) ?? filteredReviews[0] ?? null;
  // Remember the default choice too, so a re-sort or filter keeps showing the same response.
  useEffect(() => {
    if (activeReview && activeReview.review_id !== activeReviewId) setActiveReviewId(activeReview.review_id);
  }, [activeReview, activeReviewId]);

  const next = session ? nextUngraded(session.items, itemIdx, activeReview?.review_id, sort) : null;
  const goToNextUngraded = () => {
    if (next) goTo(next.itemIdx, next.reviewId);
    else if (session?.labeled_traces === session?.total_traces) notify('Every response in this session is graded.');
  };

  const handleReveal = async () => {
    if (!session || !currentBlock) return;
    const ungraded = currentBlock.reviews.filter(r => r.verdict === null).length;
    const ok = await confirm({
      title: 'Reveal the models for this position?',
      body: (
        <>
          {ungraded > 0 && <strong>{plural(ungraded, 'response')} here not graded yet. </strong>}
          Verdicts, concept checks and rankings for this position are locked afterwards. Notes and failure modes stay editable.
        </>
      ),
      action: 'Reveal position',
    });
    if (ok) await runAndReload(() => api.revealItem(session.id, currentBlock.item.id), 'Models revealed for this position.');
  };

  const handleFinalize = async () => {
    if (!session) return;
    const ungraded = session.total_traces - session.labeled_traces;
    const ok = await confirm({
      title: 'Finalize this session?',
      body: (
        <>
          {ungraded > 0 && <strong>{plural(ungraded, 'response')} not graded yet. </strong>}
          {session.blind_mode
            ? 'This reveals every model and locks all verdicts, concept checks and rankings. It cannot be undone.'
            : 'This marks the session as finished. It cannot be undone.'}
        </>
      ),
      action: 'Finalize session',
      danger: ungraded > 0,
    });
    if (ok && (await runAndReload(() => api.finalizeSession(session.id), 'Session finalized. All models are visible.'))) {
      await onFinalized().catch(notify.error);
    }
  };

  const handleSaveAnno = (category: string, comment: string) => {
    if (!pendingAnno) return;
    const { reviewId, text } = pendingAnno;
    setPendingAnno(null);
    window.getSelection()?.removeAllRanges();
    void runAndPatch(async () => [await api.addAnnotation(reviewId, { selected_text: text, category, comment })], `Tagged as ${category}`);
  };

  useReviewShortcuts({
    activeReview,
    queue: filteredReviews,
    onVerdict: review.setVerdict,
    onActivate: setActiveReviewId,
    onNextUngraded: goToNextUngraded,
    onPositionStep: delta => goTo(itemIdx + delta),
    onBoardView: setBoardView,
    onToggleArrows: () => setShowArrows(s => !s),
    onToggleHome: () => setHomeRight(s => !s),
    onOpenRank: () => setShowRankModal(true),
    onEscape: () => setPendingAnno(null),
    focusNote: id => noteRefs.current[id]?.focus(),
  });

  if (review.loadError && !session) {
    return (
      <Notice tone="fail" title="Could not load this review session" action={<Button variant="secondary" onClick={review.retryLoad}>Try again</Button>}>
        {review.loadError}
      </Notice>
    );
  }
  if (!session) return <p className="py-10 text-center text-muted">Loading session…</p>;
  if (!currentBlock) {
    return (
      <Card>
        <EmptyState title="This session has no positions" action={<Button onClick={() => onOpenPage('experiments')}>Go to Experiments</Button>}>
          Start a new review session from finished runs.
        </EmptyState>
      </Card>
    );
  }

  const activeIdx = Math.max(0, filteredReviews.findIndex(r => r.review_id === activeReview?.review_id));
  const pairStart = activeIdx - (activeIdx % 2);
  const shownReviews =
    layout === 'focus'
      ? filteredReviews.slice(activeIdx, activeIdx + 1)
      : layout === 'two-up'
      ? filteredReviews.slice(pairStart, pairStart + 2)
      : filteredReviews;

  return (
    <div className="space-y-4">
      <ReviewHeader session={session} itemIdx={itemIdx} onPosition={idx => goTo(idx)} onOpenRank={() => setShowRankModal(true)} />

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
          onCopyXgid={async xgid => {
            try {
              await navigator.clipboard.writeText(xgid);
              notify('XGID copied');
            } catch {
              notify(`Could not reach the clipboard. The XGID is ${xgid}`, 'warn');
            }
          }}
        />

        <section aria-label="Responses" className="lg:col-span-7 min-w-0 space-y-3">
          {currentBlock.reviews.length === 0 ? (
            <Card>
              <EmptyState
                title="No responses for this position"
                action={next && <Button onClick={goToNextUngraded}>Go to the next ungraded response</Button>}
              >
                The runs in this session did not cover position {itemIdx + 1}.
              </EmptyState>
            </Card>
          ) : (
            <ReviewQueueBar
              reviews={filteredReviews}
              total={currentBlock.reviews.length}
              activeReviewId={activeReview?.review_id}
              onActivate={setActiveReviewId}
              layout={layout}
              onLayout={setLayout}
              renderMode={renderMode}
              onRenderMode={setRenderMode}
              sort={sort}
              onSort={setSort}
              ungradedOnly={ungradedOnly}
              onUngradedOnly={setUngradedOnly}
              searchQ={searchQ}
              onSearch={setSearchQ}
            />
          )}
          {currentBlock.reviews.length > 0 && filteredReviews.length === 0 && (
            <Card>
              <EmptyState
                title="No response matches the filter"
                action={
                  <Button
                    variant="secondary"
                    onClick={() => {
                      setUngradedOnly(false);
                      setSearchQ('');
                    }}
                  >
                    Clear filter
                  </Button>
                }
              />
            </Card>
          )}

          <div className={layout === 'two-up' ? 'grid grid-cols-1 xl:grid-cols-2 gap-3 items-start' : 'space-y-4'}>
            {shownReviews.map(rev => (
              <ResponseCard
                key={rev.review_id}
                rev={rev}
                renderMode={renderMode}
                highlighted={activeReview?.review_id === rev.review_id && layout !== 'focus'}
                gradingLocked={gradingLocked}
                failureModes={session.failure_modes}
                concepts={currentBlock.item.gold_checklist}
                onActivate={() => setActiveReviewId(rev.review_id)}
                onVerdict={verdict => review.setVerdict(rev, verdict)}
                onHover={setHoverInspect}
                onSelectSpan={(text, clientX, clientY) =>
                  setPendingAnno({
                    reviewId: rev.review_id,
                    text,
                    x: Math.min(window.innerWidth - 310, Math.max(16, clientX - 100)),
                    y: Math.min(window.innerHeight - 300, Math.max(16, clientY + 12)),
                  })
                }
                onDeleteAnnotation={id => runAndPatch(async () => [await api.deleteAnnotation(id)])}
                onInspectPrompt={() => setPromptInspectReview(rev)}
                onNoteBlur={note => review.saveNote(rev, note)}
                onNonModelIssue={value => review.setNonModelIssue(rev, value)}
                onToggleFailureMode={fmId => review.toggleFailureMode(rev, fmId)}
                onToggleConcept={conceptId => review.toggleConcept(rev, conceptId)}
                onOpenFailureModes={() => onOpenPage('failure-modes')}
                onNextUngraded={next && !gradingLocked ? goToNextUngraded : undefined}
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
          key={`${pendingAnno.reviewId}-${pendingAnno.text}`}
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
          onOpenResults={() => onOpenPage('results')}
          onReveal={handleReveal}
          onFinalize={handleFinalize}
        />
      )}
      {confirmDialog}
    </div>
  );
};
