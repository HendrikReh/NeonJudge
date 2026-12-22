import React, { useEffect, useRef } from 'react';
import type { ResponseReviewData, ReviewSessionDetail } from '../../types';
import { plural } from '../../utils/labels';
import { Badge, Button, Card, Checkbox, FIELD, ProgressBar, SegmentedControl, cx } from '../ui/primitives';
import { type PositionStatus, positionStatus, type ReviewSort } from './reviewState';

export type ReviewLayout = 'focus' | 'stack' | 'two-up';
export type ProseRenderMode = 'rendered' | 'raw';

const STATUS_TEXT: Record<PositionStatus, string> = {
  empty: 'no responses in this session',
  open: 'not graded',
  partial: 'partly graded',
  done: 'graded',
};
const STATUS_STYLE: Record<PositionStatus, string> = {
  empty: 'border-dashed border-line-strong text-muted opacity-60',
  open: 'border-line-strong text-soft',
  partial: 'border-accent-hover text-ink',
  done: 'border-pass bg-pass-tint text-pass-ink',
};

/** Grading progress, whether models are hidden, every position at a glance, and Rank & reveal. */
export const ReviewHeader: React.FC<{
  session: ReviewSessionDetail;
  itemIdx: number;
  onPosition: (idx: number) => void;
  onOpenRank: () => void;
}> = ({ session, itemIdx, onPosition, onOpenRank }) => {
  const block = session.items[itemIdx];
  const { labeled_traces: graded, total_traces: total, open_coding_target: target } = session;
  const strip = useRef<HTMLOListElement>(null);
  useEffect(() => {
    strip.current?.children[itemIdx]?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }, [itemIdx]);
  return (
    <Card as="section" className="px-4 py-3 space-y-3">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
        <h1 className="sr-only">Review: {session.name}</h1>
        <div className="flex items-center gap-3 flex-1 min-w-[18rem]">
          <span className="text-sm font-semibold tabular-nums whitespace-nowrap">
            {graded} of {total} graded
          </span>
          <ProgressBar value={graded} max={total} label="Responses graded" className="flex-1 max-w-72" />
          {graded < target && (
            <span className="text-muted whitespace-nowrap" title="Reading this many responses is usually enough to see which failures recur.">
              {total < target ? 'Grade them all to see patterns' : `Aim for at least ${target}`}
            </span>
          )}
        </div>
        <BlindBadge session={session} revealed={block.revealed} />
        <Button variant="secondary" onClick={onOpenRank} title="Shortcut: R">
          {session.status === 'finalized' ? 'Rankings' : session.blind_mode ? 'Rank & reveal…' : 'Rank & finish…'}
        </Button>
      </div>

      <nav aria-label="Positions" className="flex items-center gap-2">
        <Button variant="ghost" size="sm" disabled={itemIdx === 0} onClick={() => onPosition(itemIdx - 1)} aria-label="Previous position" title="Previous position (K)">
          ←
        </Button>
        <ol ref={strip} className="flex gap-1 overflow-x-auto py-1 px-0.5 [scrollbar-width:thin]">
          {session.items.map((b, i) => {
            const status = positionStatus(b);
            const text = `Position ${i + 1}: ${STATUS_TEXT[status]}`;
            return (
              <li key={b.item.id}>
                <button
                  type="button"
                  onClick={() => onPosition(i)}
                  aria-label={text}
                  title={text}
                  aria-current={i === itemIdx ? 'step' : undefined}
                  className={cx(
                    'min-w-8 h-7 px-1.5 whitespace-nowrap rounded border font-medium tabular-nums',
                    STATUS_STYLE[status],
                    i === itemIdx ? 'ring-2 ring-accent-ink opacity-100' : 'hover:border-muted'
                  )}
                >
                  {i + 1}
                  {status === 'done' && <span aria-hidden> ✓</span>}
                </button>
              </li>
            );
          })}
        </ol>
        <Button
          variant="ghost"
          size="sm"
          disabled={itemIdx >= session.items.length - 1}
          onClick={() => onPosition(itemIdx + 1)}
          aria-label="Next position"
          title="Next position (J)"
        >
          →
        </Button>
      </nav>
    </Card>
  );
};

const BlindBadge: React.FC<{ session: ReviewSessionDetail; revealed: boolean }> = ({ session, revealed }) => {
  if (!session.blind_mode) return <Badge title="This session was created without blinding.">Models visible</Badge>;
  if (session.status === 'finalized') return <Badge title="Verdicts, concept checks and rankings are locked.">Finalized, verdicts locked</Badge>;
  if (revealed) return <Badge title="Verdicts, concept checks and rankings of this position are locked.">Position revealed, verdicts locked</Badge>;
  return session.reveal_policy === 'strict_blind' ? (
    <Badge tone="warn" title="Models stay hidden until you finalize the whole session.">Blind until finalized</Badge>
  ) : (
    <Badge tone="warn" title="Models stay hidden until you reveal this position.">Blind until revealed</Badge>
  );
};

/** The responses to this position as tabs, plus how they are shown, sorted and filtered. */
export const ReviewQueueBar: React.FC<{
  reviews: ResponseReviewData[];
  /** Responses at this position before the filters. */
  total: number;
  activeReviewId: number | undefined;
  onActivate: (reviewId: number) => void;
  layout: ReviewLayout;
  onLayout: (layout: ReviewLayout) => void;
  renderMode: ProseRenderMode;
  onRenderMode: (mode: ProseRenderMode) => void;
  sort: ReviewSort;
  onSort: (sort: ReviewSort) => void;
  ungradedOnly: boolean;
  onUngradedOnly: (on: boolean) => void;
  searchQ: string;
  onSearch: (q: string) => void;
}> = ({
  reviews,
  total,
  activeReviewId,
  onActivate,
  layout,
  onLayout,
  renderMode,
  onRenderMode,
  sort,
  onSort,
  ungradedOnly,
  onUngradedOnly,
  searchQ,
  onSearch,
}) => {
  const filtersOn = ungradedOnly || searchQ.trim() !== '';
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div role="group" aria-label="Responses" className="flex flex-wrap items-center gap-1.5">
          {reviews.map(r => {
            const on = r.review_id === activeReviewId;
            return (
              <button
                key={r.review_id}
                type="button"
                aria-pressed={on}
                onClick={() => onActivate(r.review_id)}
                className={cx(
                  'px-2.5 py-1.5 rounded-lg border font-medium flex items-center gap-1.5 max-w-64',
                  on ? 'bg-accent-tint border-accent-ink text-ink' : 'bg-panel border-line-strong text-soft hover:border-muted'
                )}
              >
                <VerdictMark verdict={r.verdict} />
                <span className="truncate">{r.revealed ? r.model_id : r.blind_alias}</span>
                {!r.code_eval_passed && (
                  <span title="A code check failed" className="text-warn-ink">
                    <span aria-hidden>⚠</span>
                    <span className="sr-only">code check failed</span>
                  </span>
                )}
              </button>
            );
          })}
          {filtersOn && <span className="text-muted">{reviews.length} of {plural(total, 'response')} shown</span>}
        </div>
        <SegmentedControl
          label="Responses on screen"
          value={layout}
          onChange={onLayout}
          options={[
            { value: 'focus', label: 'One' },
            { value: 'two-up', label: 'Side by side' },
            { value: 'stack', label: 'All' },
          ]}
        />
      </div>
      <details className="group">
        <summary className="list-none [&::-webkit-details-marker]:hidden inline-flex items-center gap-1.5 text-muted hover:text-ink">
          <span aria-hidden className="transition group-open:rotate-90">▸</span> Sort, filter and text format
        </summary>
        <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-2">
          <label className="flex items-center gap-2">
            <span className="text-muted">Order</span>
            <select value={sort} onChange={e => onSort(e.target.value as ReviewSort)} className={cx(FIELD, 'w-auto')}>
              <option value="failed_checks_first">Failed code checks first</option>
              <option value="blinded">Response A, B, C…</option>
            </select>
          </label>
          <Checkbox checked={ungradedOnly} onChange={e => onUngradedOnly(e.target.checked)}>
            Ungraded only
          </Checkbox>
          <input
            type="search"
            aria-label="Search responses and notes"
            value={searchQ}
            onChange={e => onSearch(e.target.value)}
            placeholder="Search responses and notes"
            className={cx(FIELD, 'w-56')}
          />
          <SegmentedControl
            label="Text format"
            value={renderMode}
            onChange={onRenderMode}
            options={[
              { value: 'rendered', label: 'Rendered' },
              { value: 'raw', label: 'Raw .md' },
            ]}
          />
        </div>
      </details>
    </div>
  );
};

const VerdictMark: React.FC<{ verdict: 'pass' | 'fail' | null }> = ({ verdict }) =>
  verdict === null ? (
    <span title="Not graded" className="w-3 h-3 rounded-full border border-muted">
      <span className="sr-only">not graded</span>
    </span>
  ) : (
    <span title={verdict === 'pass' ? 'Pass' : 'Fail'} className={cx('font-bold', verdict === 'pass' ? 'text-pass-ink' : 'text-fail-ink')}>
      <span aria-hidden>{verdict === 'pass' ? '✓' : '✕'}</span>
      <span className="sr-only">{verdict}</span>
    </span>
  );
