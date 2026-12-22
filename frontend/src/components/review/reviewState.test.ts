import { describe, expect, it } from 'vitest';
import type { ResponseReviewData, ReviewSessionDetail } from '../../types';
import { firstOpenPosition, gradingHint, nextUngraded, positionStatus, sortReviews, withReviews } from './reviewState';

const review = (review_id: number, patch: Partial<ResponseReviewData> = {}) =>
  ({ review_id, verdict: null, annotations: [], rank_order: null, ...patch }) as unknown as ResponseReviewData;

const session = {
  id: 1,
  labeled_traces: 0,
  items: [{ reviews: [review(1), review(2)] }, { reviews: [review(3)] }],
} as unknown as ReviewSessionDetail;

describe('withReviews', () => {
  it('replaces the returned reviews and leaves other positions untouched', () => {
    const next = withReviews(session, [review(1, { rank_order: 1 }), review(2, { verdict: 'fail' })]);
    expect(next.items[0].reviews.map(r => [r.rank_order, r.verdict])).toEqual([[1, null], [null, 'fail']]);
    expect(next.items[1]).toBe(session.items[1]);
    expect(next.labeled_traces).toBe(1);
  });

  it('ignores reviews of another session', () => {
    expect(withReviews(session, [review(99, { verdict: 'pass' })])).toEqual(session);
  });
});

describe('grading progress', () => {
  const graded = (id: number) => review(id, { verdict: 'pass', code_eval_passed: true });
  const open = (id: number, code_eval_passed = true) => review(id, { code_eval_passed });
  const items = (...blocks: ResponseReviewData[][]) => blocks.map(reviews => ({ reviews }));

  it('hints at more grading only while there is some left to do', () => {
    const hint = (labeled_traces: number, total_traces: number, status = 'in_progress') =>
      gradingHint({ labeled_traces, total_traces, status, open_coding_target: 30 });
    expect(hint(2, 3)).toBe('Grade them all to see patterns');
    expect(hint(3, 3)).toBeNull();
    expect(hint(2, 3, 'finalized')).toBeNull();
    expect(hint(29, 40)).toBe('Aim for at least 30');
    expect(hint(30, 40)).toBeNull();
    expect(hint(0, 0)).toBeNull();
  });

  it('tells an empty position from an ungraded one', () => {
    expect(items([], [open(1)], [open(1), graded(2)], [graded(1)]).map(positionStatus)).toEqual(['empty', 'open', 'partial', 'done']);
  });

  it('starts at the first position that needs grading, skipping empty ones', () => {
    expect(firstOpenPosition(items([], [graded(1)], [open(2)]))).toBe(2);
    expect(firstOpenPosition(items([], [graded(1)]))).toBe(1);
    expect(firstOpenPosition(items([], []))).toBe(0);
  });

  it('puts failed code checks first and otherwise keeps the blinded order', () => {
    const list = [open(1), open(2, false), open(3)];
    expect(sortReviews(list, 'failed_checks_first').map(r => r.review_id)).toEqual([2, 1, 3]);
    expect(sortReviews(list, 'blinded').map(r => r.review_id)).toEqual([1, 2, 3]);
  });

  it('finds the next ungraded response here, in later positions, then from the top', () => {
    const list = items([open(1), graded(2)], [], [graded(3), open(4)]);
    expect(nextUngraded(list, 0, 2, 'blinded')).toEqual({ itemIdx: 2, reviewId: 4 });
    expect(nextUngraded(list, 2, 4, 'blinded')).toEqual({ itemIdx: 0, reviewId: 1 });
    expect(nextUngraded(list, 1, undefined, 'blinded')).toEqual({ itemIdx: 2, reviewId: 4 });
  });

  it('returns null when nothing else is ungraded', () => {
    expect(nextUngraded(items([open(1)], [graded(2)]), 0, 1, 'blinded')).toBeNull();
    expect(nextUngraded(items([graded(1)]), 0, 1, 'blinded')).toBeNull();
  });
});
