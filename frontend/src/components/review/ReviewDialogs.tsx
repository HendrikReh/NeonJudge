import React, { useState } from 'react';
import type { ResponseReviewData, ReviewSessionDetail, ReviewSessionItemBlock } from '../../types';
import { Modal } from '../ui/primitives';
import { LOCKED_HINT } from './BoardPanel';

export const ANNO_CATEGORIES = [
  'Hallucinated Board',
  'Illegal Move',
  'Wrong Pip/Shot Math',
  'Score Blindness',
  'Generic Fluff',
  'Sharp Insight',
  'Clear Coaching',
];

export interface PendingAnnotation {
  reviewId: number;
  text: string;
  x: number;
  y: number;
}

/** Floating form to tag a selected span of a response with a category and optional note. */
export const AnnotationPopover: React.FC<{
  pending: PendingAnnotation;
  initialCategory: string;
  onCategoryChange: (category: string) => void;
  onCancel: () => void;
  onSave: (category: string, comment: string) => void;
}> = ({ pending, initialCategory, onCategoryChange, onCancel, onSave }) => {
  const [category, setCategory] = useState(initialCategory);
  const [comment, setComment] = useState('');
  return (
    <div
      style={{ left: pending.x, top: pending.y }}
      className="fixed z-50 w-72 bg-slate-900 border border-sky-500 rounded-xl shadow-2xl p-3 space-y-2 text-xs"
    >
      <div className="flex justify-between font-semibold">
        <span>Annotate Selected Span</span>
        <button onClick={onCancel} className="text-slate-400">✕</button>
      </div>
      <div className="p-2 rounded bg-slate-950 border border-slate-800 italic text-slate-300 line-clamp-2">
        "{pending.text}"
      </div>
      <select value={category} onChange={e => { setCategory(e.target.value); onCategoryChange(e.target.value); }} className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5">
        {ANNO_CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
      </select>
      <input value={comment} onChange={e => setComment(e.target.value)} placeholder="Optional note..." className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5" />
      <div className="flex justify-end gap-2">
        <button onClick={onCancel} className="px-2.5 py-1 rounded border border-slate-700">Cancel</button>
        <button onClick={() => onSave(category, comment.trim())} className="px-3 py-1 rounded bg-sky-600 text-white font-medium">Save Tag</button>
      </div>
    </div>
  );
};

/** The exact prompt (and vision image) a revealed response was generated from. */
export const PromptInspectModal: React.FC<{ review: ResponseReviewData; onClose: () => void }> = ({ review, onClose }) => (
  <Modal title={`Exact LLM Input Payload (${review.blind_alias})`} onClose={onClose}>
    {review.rendered_image_url && (
      <img src={review.rendered_image_url} alt="Vision board input" className="w-full rounded-lg border border-slate-700" />
    )}
    <pre className="text-xs font-mono whitespace-pre-wrap p-3 rounded-lg bg-slate-950 border border-slate-800">
      {review.rendered_prompt_text ?? 'Hidden until this position is revealed.'}
    </pre>
  </Modal>
);

/** Per-position ranking, unblinding and finalize controls. */
export const RankRevealModal: React.FC<{
  session: ReviewSessionDetail;
  block: ReviewSessionItemBlock;
  positionNumber: number;
  gradingLocked: boolean;
  onClose: () => void;
  onRank: (reviewId: number, rank: number) => void;
  onOpenAnalytics: () => void;
  onReveal: () => void;
  onFinalize: () => void;
}> = ({ session, block, positionNumber, gradingLocked, onClose, onRank, onOpenAnalytics, onReveal, onFinalize }) => (
  <Modal title={<>Per-Position Ranking &amp; Unblinding (Pos {positionNumber})</>} onClose={onClose}>
    {block.reviews.map(r => (
      <div key={r.review_id} className="p-3 rounded-lg bg-slate-950 border border-slate-800 flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="font-semibold">{r.revealed ? `${r.model_id} (${r.model_provider})` : r.blind_alias}</div>
          <div className="text-slate-400 font-mono">
            Human: {r.verdict || 'unlabeled'} · Code: {r.code_eval_passed ? 'PASS' : 'FAIL'} · Failures: {r.failure_mode_ids.length}
          </div>
        </div>
        <div className="flex gap-1">
          {Array.from({ length: block.reviews.length }, (_, i) => i + 1).map(rk => (
            <button
              key={rk}
              disabled={gradingLocked}
              title={gradingLocked ? LOCKED_HINT : undefined}
              onClick={() => onRank(r.review_id, rk)}
              className={`px-2.5 py-1 rounded border font-mono disabled:opacity-50 disabled:cursor-not-allowed ${
                r.rank_order === rk ? 'bg-sky-600 border-sky-500 text-white' : 'bg-slate-900 border-slate-700'
              }`}
            >
              #{rk}
            </button>
          ))}
        </div>
      </div>
    ))}

    <div className="pt-3 border-t border-slate-800 flex flex-wrap items-center justify-between gap-2">
      <button onClick={onOpenAnalytics} className="px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-950 hover:border-sky-500">
        Open Pass-All &amp; TPR/TNR Analytics →
      </button>
      <div className="flex gap-2">
        {session.reveal_policy === 'per_position' && !block.revealed && (
          <button onClick={onReveal} className="px-3.5 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white font-medium">
            Reveal This Position
          </button>
        )}
        {session.status !== 'finalized' && (
          <button onClick={onFinalize} className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-medium">
            Finalize &amp; Unblind Session
          </button>
        )}
      </div>
    </div>
  </Modal>
);
