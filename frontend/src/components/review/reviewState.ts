import type { ResponseReviewData, ReviewSessionDetail, ReviewSessionItemBlock } from '../../types';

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

export type ReviewSort = 'failed_checks_first' | 'blinded';
export type PositionStatus = 'empty' | 'open' | 'partial' | 'done';

/** Responses in display order; the sort is stable, so ties keep the blinded order. */
export function sortReviews(reviews: ResponseReviewData[], sort: ReviewSort): ResponseReviewData[] {
  return sort === 'blinded'
    ? [...reviews]
    : [...reviews].sort((a, b) => Number(a.code_eval_passed) - Number(b.code_eval_passed));
}

/** How far a position is graded. `empty`: the session's runs have no response for it. */
export function positionStatus(block: Pick<ReviewSessionItemBlock, 'reviews'>): PositionStatus {
  const graded = block.reviews.filter(r => r.verdict !== null).length;
  if (block.reviews.length === 0) return 'empty';
  if (graded === 0) return 'open';
  return graded === block.reviews.length ? 'done' : 'partial';
}

/** How much more to grade, or null when nothing is left to do: the target is reached, everything is graded, or the session is finalized. */
export function gradingHint(
  session: Pick<ReviewSessionDetail, 'status' | 'labeled_traces' | 'total_traces' | 'open_coding_target'>
): string | null {
  const { labeled_traces: graded, total_traces: total, open_coding_target: target } = session;
  if (session.status === 'finalized' || graded >= Math.min(total, target)) return null;
  return total < target ? 'Grade them all to see patterns' : `Aim for at least ${target}`;
}

/** Where to start: the first position with an ungraded response, else the first with any response. */
export function firstOpenPosition(items: Array<Pick<ReviewSessionItemBlock, 'reviews'>>): number {
  const find = (...wanted: PositionStatus[]) => items.findIndex(b => wanted.includes(positionStatus(b)));
  const open = find('open', 'partial');
  return Math.max(0, open >= 0 ? open : find('done'));
}

/** The next ungraded response after the current one: the rest of this position first, then later positions, then from the top. */
export function nextUngraded(
  items: Array<Pick<ReviewSessionItemBlock, 'reviews'>>,
  itemIdx: number,
  reviewId: number | undefined,
  sort: ReviewSort
): { itemIdx: number; reviewId: number } | null {
  const all = items.flatMap((block, idx) => sortReviews(block.reviews, sort).map(r => ({ itemIdx: idx, reviewId: r.review_id, open: r.verdict === null })));
  const here = all.findIndex(r => r.reviewId === reviewId);
  // With no response selected (an empty position), start at the first response of a later position.
  const start = here >= 0 ? here + 1 : all.filter(r => r.itemIdx < itemIdx).length;
  const next = [...all.slice(start), ...all.slice(0, start)].find(r => r.open && r.reviewId !== reviewId);
  return next ? { itemIdx: next.itemIdx, reviewId: next.reviewId } : null;
}
