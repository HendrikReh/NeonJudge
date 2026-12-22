import { useCallback, useEffect, useState } from 'react';
import { api } from '../../api/client';
import { useLatest } from '../../hooks/useLatest';
import type { ResponseReviewData, ReviewSessionDetail } from '../../types';
import { withReviews } from './reviewState';

export const errorText = (err: unknown) => (err instanceof Error ? err.message : String(err));

/** Loads a review session, applies review updates locally, and owns the page toast. */
export function useReviewSession(sessionId: number | null, onLabeledChange?: (sessionId: number, labeledTraces: number) => void) {
  const [session, setSession] = useState<ReviewSessionDetail | null>(null);
  const [toast, setToast] = useState('');

  const latest = useLatest(sessionId);

  const flash = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(''), 2400);
  }, []);

  const loadSession = useCallback(async () => {
    if (sessionId) await latest(api.getSession(sessionId), setSession);
  }, [latest, sessionId]);

  useEffect(() => {
    loadSession().catch(err => flash(String(err)));
  }, [loadSession, flash]);

  useEffect(() => {
    if (session) onLabeledChange?.(session.id, session.labeled_traces);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- report changed counts, not a new callback identity
  }, [session?.id, session?.labeled_traces]);

  /**
   * Run an action that returns the review(s) it changed and show them, without reloading the session.
   * Errors (e.g. a 409 grading lock) become a toast instead of failing silently.
   */
  const runAndPatch = async (action: () => Promise<ResponseReviewData[]>, success?: string) => {
    try {
      const updated = await action();
      setSession(prev => prev && withReviews(prev, updated));
      if (success) flash(success);
    } catch (err) {
      flash(errorText(err));
    }
  };

  const updateReview = (rev: ResponseReviewData, patch: Parameters<typeof api.updateReview>[1]) =>
    runAndPatch(async () => [await api.updateReview(rev.review_id, patch)]);

  /** For reveal and finalize, which change every review: run the action, then reload the session. */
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
    runAndPatch,
    runAndReload,
    setVerdict: (rev: ResponseReviewData, verdict: 'pass' | 'fail') =>
      updateReview(rev, { verdict: rev.verdict === verdict ? '' : verdict }),
    toggleFailureMode: (rev: ResponseReviewData, fmId: number) =>
      updateReview(rev, { failure_mode_ids: toggle(rev.failure_mode_ids, fmId) }),
    toggleConcept: (rev: ResponseReviewData, conceptId: string) =>
      updateReview(rev, { checked_concepts: toggle(rev.checked_concepts, conceptId) }),
    /** Called on every blur of the journal, so an unchanged note is not saved again. */
    saveNote: async (rev: ResponseReviewData, note: string) => {
      if (note !== rev.open_coding_note) await updateReview(rev, { open_coding_note: note });
    },
    setNonModelIssue: (rev: ResponseReviewData, value: boolean) => updateReview(rev, { non_model_issue: value }),
  };
}
