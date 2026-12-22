import type { ResponseReviewData, ReviewSessionDetail } from '../../types';

/** The session with `updated` reviews swapped in and its labelled count recomputed. */
export function withReviews(session: ReviewSessionDetail, updated: ResponseReviewData[]): ReviewSessionDetail {
  const byId = new Map(updated.map(r => [r.review_id, r]));
  const items = session.items.map(block =>
    block.reviews.some(r => byId.has(r.review_id))
      ? { ...block, reviews: block.reviews.map(r => byId.get(r.review_id) ?? r) }
      : block
  );
  const labeled = items.flatMap(b => b.reviews).filter(r => r.verdict !== null).length;
  return { ...session, items, labeled_traces: labeled };
}
