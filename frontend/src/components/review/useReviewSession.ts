import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import type { ResponseReviewData, ReviewSessionDetail } from '../../types';

export const errorText = (err: unknown) => (err instanceof Error ? err.message : String(err));

/** Loads a review session, applies review updates locally, and owns the page toast. */
export function useReviewSession(sessionId: number | null, onLabeledChange?: (sessionId: number, labeledTraces: number) => void) {
  const [session, setSession] = useState<ReviewSessionDetail | null>(null);
  const [toast, setToast] = useState('');

  const flash = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(''), 2400);
  };

  const loadSession = async () => {
    if (!sessionId) return;
    setSession(await api.getSession(sessionId));
  };

  useEffect(() => {
    loadSession().catch(err => flash(String(err)));
  }, [sessionId]);

  useEffect(() => {
    if (session) onLabeledChange?.(session.id, session.labeled_traces);
  }, [session?.id, session?.labeled_traces]);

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

  /** PATCH a review and show the server's message (e.g. a 409 grading lock) instead of failing silently. */
  const updateReview = async (rev: ResponseReviewData, patch: Parameters<typeof api.updateReview>[1]) => {
    try {
      patchReviewLocal(await api.updateReview(rev.review_id, patch));
    } catch (err) {
      flash(errorText(err));
    }
  };

  /** Run an action that changes the session server-side, then reload it; errors become a toast. */
  const runAndReload = async (action: () => Promise<unknown>, success?: string) => {
    try {
      await action();
      await loadSession();
      if (success) flash(success);
    } catch (err) {
      flash(errorText(err));
    }
  };

  const toggle = <T,>(list: T[], value: T) => (list.includes(value) ? list.filter(x => x !== value) : [...list, value]);

  return {
    session,
    toast,
    flash,
    loadSession,
    runAndReload,
    setVerdict: (rev: ResponseReviewData, verdict: 'pass' | 'fail') =>
      updateReview(rev, { verdict: rev.verdict === verdict ? '' : verdict }),
    toggleFailureMode: (rev: ResponseReviewData, fmId: number) =>
      updateReview(rev, { failure_mode_ids: toggle(rev.failure_mode_ids, fmId) }),
    toggleConcept: (rev: ResponseReviewData, conceptId: string) =>
      updateReview(rev, { checked_concepts: toggle(rev.checked_concepts, conceptId) }),
    saveNote: (rev: ResponseReviewData, note: string) => updateReview(rev, { open_coding_note: note }),
    setNonModelIssue: (rev: ResponseReviewData, value: boolean) => updateReview(rev, { non_model_issue: value }),
  };
}
