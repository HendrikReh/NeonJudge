import React from 'react';
import type { ResponseReviewData, ReviewSessionDetail, ReviewSessionItemBlock } from '../../types';
import { Button, Card, SegmentedControl } from '../ui/primitives';

export type ReviewLayout = 'focus' | 'stack' | 'two-up';
export type ProseRenderMode = 'rendered' | 'raw';
export type Triage = 'code_failed_first' | 'default' | 'unreviewed';

/** Session name, progress and blinding badges, position navigation, layout switch and Rank & Reveal. */
export const ReviewHeader: React.FC<{
  session: ReviewSessionDetail;
  block: ReviewSessionItemBlock;
  itemIdx: number;
  gradingLocked: boolean;
  onPosition: (idx: number) => void;
  layout: ReviewLayout;
  onLayout: (layout: ReviewLayout) => void;
  renderMode: ProseRenderMode;
  onRenderMode: (mode: ProseRenderMode) => void;
  onOpenRank: () => void;
}> = ({
  session,
  block,
  itemIdx,
  gradingLocked,
  onPosition,
  layout,
  onLayout,
  renderMode,
  onRenderMode,
  onOpenRank,
}) => (
  <Card className="px-4 py-2.5 flex flex-wrap items-center justify-between gap-2">
    <div className="flex flex-wrap items-center gap-2">
      <span className="font-semibold text-sm">{session.name}</span>
      <span className="px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 font-mono">
        Pos {itemIdx + 1}/{session.items.length}
      </span>
      <span className="px-2 py-0.5 rounded-full bg-sky-950/70 border border-sky-800 text-sky-200 font-mono">
        Labeled {session.labeled_traces}/{session.total_traces} (Open Coding target: {session.open_coding_target})
      </span>
      <span
        className={`px-2 py-0.5 rounded-full border font-medium ${
          block.revealed
            ? 'bg-emerald-950/60 border-emerald-700 text-emerald-300'
            : 'bg-amber-950/60 border-amber-700 text-amber-300'
        }`}
      >
        {block.revealed
          ? gradingLocked ? 'Unblinded · Grading Locked' : 'Unblinded'
          : session.reveal_policy === 'strict_blind'
          ? 'Strict Blind (Locked)'
          : 'Blinded (Per Position)'}
      </span>
    </div>

    <div className="flex flex-wrap items-center gap-2">
      <div className="inline-flex rounded-lg border border-slate-700 bg-slate-950 p-0.5">
        <button disabled={itemIdx === 0} onClick={() => onPosition(itemIdx - 1)} className="px-2 py-1 disabled:opacity-40">
          ← Prev Pos
        </button>
        <button disabled={itemIdx >= session.items.length - 1} onClick={() => onPosition(itemIdx + 1)} className="px-2 py-1 disabled:opacity-40">
          Next Pos →
        </button>
      </div>

      <SegmentedControl
        value={renderMode}
        onChange={onRenderMode}
        options={[
          { value: 'rendered', label: 'Rendered' },
          { value: 'raw', label: 'Raw .md' },
        ]}
      />

      <SegmentedControl
        value={layout}
        onChange={onLayout}
        options={(['focus', 'stack', 'two-up'] as const).map(m => ({ value: m, label: m }))}
      />

      <Button onClick={onOpenRank}>Rank &amp; Reveal (R)</Button>
    </div>
  </Card>
);

/** Reviewer queue for this position: one chip per response, triage order and text search. */
export const ReviewQueueBar: React.FC<{
  reviews: ResponseReviewData[];
  activeReviewId: number | undefined;
  onActivate: (reviewId: number) => void;
  triage: Triage;
  onTriage: (triage: Triage) => void;
  searchQ: string;
  onSearch: (q: string) => void;
}> = ({ reviews, activeReviewId, onActivate, triage, onTriage, searchQ, onSearch }) => (
  <Card className="px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2">
    <div className="flex flex-wrap items-center gap-1.5">
      {reviews.map(r => {
        const on = r.review_id === activeReviewId;
        const dot = r.verdict === 'pass' ? 'bg-emerald-400' : r.verdict === 'fail' ? 'bg-rose-400' : 'bg-slate-600';
        return (
          <button
            key={r.review_id}
            onClick={() => onActivate(r.review_id)}
            className={`px-2.5 py-1 rounded-lg border font-medium flex items-center gap-1.5 transition ${
              on ? 'bg-sky-600 border-sky-500 text-white' : 'bg-slate-950 border-slate-700 text-slate-200'
            }`}
          >
            <span className={`w-2 h-2 rounded-full ${dot}`} />
            <span>{r.revealed ? r.model_id : r.blind_alias}</span>
            {!r.code_eval_passed && <span className="px-1 rounded bg-rose-900 text-rose-200 font-mono">!</span>}
          </button>
        );
      })}
    </div>
    <div className="flex items-center gap-2">
      <select
        value={triage}
        onChange={e => onTriage(e.target.value as Triage)}
        className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1"
      >
        <option value="code_failed_first">Sort: Code-Eval Failed First</option>
        <option value="default">Sort: Blinded Order</option>
        <option value="unreviewed">Filter: Unreviewed Only</option>
      </select>
      <input
        value={searchQ}
        onChange={e => onSearch(e.target.value)}
        placeholder="Search prose/notes..."
        className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 w-40"
      />
    </div>
  </Card>
);
