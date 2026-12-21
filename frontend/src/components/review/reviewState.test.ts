import { describe, expect, it } from 'vitest';
import type { ResponseReviewData, ReviewSessionDetail } from '../../types';
import { withReviews } from './reviewState';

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
