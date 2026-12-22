import { useCallback, useEffect, useState } from 'react';
import { api } from '../../api/client';
import { useLatest } from '../../hooks/useLatest';
import type { ResponseReviewData, ReviewSessionDetail } from '../../types';
import { errorText } from '../../utils/errors';
import { useNotify } from '../ui/toast';
import { withReviews } from './reviewState';

/** Loads a review session and applies review updates locally. */
export function useReviewSession(sessionId: number, onLabeledChange?: (sessionId: number, labeledTraces: number) => void) {
  const [session, setSession] = useState<ReviewSessionDetail | null>(null);
  const [loadError, setLoadError] = useState('');
  const notify = useNotify();

  const latest = useLatest(sessionId);

  const loadSession = useCallback(() => latest(api.getSession(sessionId), setSession), [latest, sessionId]);

  const load = useCallback(() => {
    setLoadError('');
    loadSession().catch(err => setLoadError(errorText(err)));
  }, [loadSession]);

  useEffect(load, [load]);

  useEffect(() => {
    if (session) onLabeledChange?.(session.id, session.labeled_traces);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- report changed counts, not a new callback identity
  }, [session?.id, session?.labeled_traces]);

  /**
   * Run an action that returns the review(s) it changed and show them, without reloading the session.
   * Errors (e.g. a 409 grading lock) are shown instead of failing silently. Resolves to whether it worked.
   */
  const runAndPatch = async (action: () => Promise<ResponseReviewData[]>, success?: string) => {
    try {
      const updated = await action();
      setSession(prev => prev && withReviews(prev, updated));
      if (success) notify(success);
      return true;
    } catch (err) {
      notify.error(err, 'Not saved');
      return false;
    }
  };

  const updateReview = (rev: ResponseReviewData, patch: Parameters<typeof api.updateReview>[1]) =>
    runAndPatch(async () => [await api.updateReview(rev.review_id, patch)]);

  /** For reveal and finalize, which change every review: run the action, then reload the session. */
  const runAndReload = async (action: () => Promise<unknown>, success?: string) => {
    try {
      await action();
      await loadSession();
      if (success) notify(success);
      return true;
    } catch (err) {
      notify.error(err);
      return false;
    }
  };

  const toggle = <T,>(list: T[], value: T) => (list.includes(value) ? list.filter(x => x !== value) : [...list, value]);

  return {
    session,
    loadError,
    retryLoad: load,
    runAndPatch,
    runAndReload,
    setVerdict: (rev: ResponseReviewData, verdict: 'pass' | 'fail') =>
      updateReview(rev, { verdict: rev.verdict === verdict ? '' : verdict }),
    toggleFailureMode: (rev: ResponseReviewData, fmId: number) =>
      updateReview(rev, { failure_mode_ids: toggle(rev.failure_mode_ids, fmId) }),
    toggleConcept: (rev: ResponseReviewData, conceptId: string) =>
      updateReview(rev, { checked_concepts: toggle(rev.checked_concepts, conceptId) }),
    /** Called on every blur of the note field, so an unchanged note is not saved again. */
    saveNote: async (rev: ResponseReviewData, note: string) => {
      if (note === rev.open_coding_note) return;
      await runAndPatch(async () => [await api.updateReview(rev.review_id, { open_coding_note: note })], 'Note saved');
    },
    setNonModelIssue: (rev: ResponseReviewData, value: boolean) => updateReview(rev, { non_model_issue: value }),
  };
}
