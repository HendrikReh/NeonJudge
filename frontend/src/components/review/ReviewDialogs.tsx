import React, { useState } from 'react';
import type { ResponseReviewData, ReviewSessionDetail, ReviewSessionItemBlock } from '../../types';
import { plural } from '../../utils/labels';
import { Button, FIELD, Field, Modal, RemoveButton, Select, cx } from '../ui/primitives';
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
    <form
      aria-label="Tag the selected text"
      style={{ left: pending.x, top: pending.y }}
      onSubmit={e => {
        e.preventDefault();
        onSave(category, comment.trim());
      }}
      onKeyDown={e => {
        if (e.key === 'Escape') onCancel();
      }}
      className="fixed z-50 w-72 bg-raised border border-line-strong rounded-xl shadow-2xl p-3 space-y-2.5"
    >
      <div className="flex justify-between items-center font-semibold">
        Tag as evidence
        <RemoveButton label="Cancel" onClick={onCancel} />
      </div>
      <div className="text-soft line-clamp-2">“{pending.text}”</div>
      <Field label="Category">
        <Select
          value={category}
          onChange={e => {
            setCategory(e.target.value);
            onCategoryChange(e.target.value);
          }}
        >
          {ANNO_CATEGORIES.map(c => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Comment (optional)">
        <input value={comment} onChange={e => setComment(e.target.value)} className={FIELD} />
      </Field>
      <div className="flex justify-end">
        <Button type="submit">Add evidence</Button>
      </div>
    </form>
  );
};

/** The exact prompt (and vision image) a revealed response was generated from. */
export const PromptInspectModal: React.FC<{ review: ResponseReviewData; onClose: () => void }> = ({ review, onClose }) => (
  <Modal title={`Exact prompt for ${review.model_id ?? review.blind_alias}`} onClose={onClose}>
    {review.rendered_image_url && (
      <img src={review.rendered_image_url} alt="Board image sent to the model" className="w-full rounded-lg border border-line-strong" />
    )}
    <pre className="font-mono whitespace-pre-wrap p-3 rounded-lg bg-inset border border-line">
      {review.rendered_prompt_text ?? 'Hidden until this position is revealed.'}
    </pre>
  </Modal>
);

/** Rank the responses to one position, reveal their models, or finish the whole session. */
export const RankRevealModal: React.FC<{
  session: ReviewSessionDetail;
  block: ReviewSessionItemBlock;
  positionNumber: number;
  gradingLocked: boolean;
  onClose: () => void;
  onRank: (reviewId: number, rank: number) => void;
  onOpenResults: () => void;
  onReveal: () => void;
  onFinalize: () => void;
}> = ({ session, block, positionNumber, gradingLocked, onClose, onRank, onOpenResults, onReveal, onFinalize }) => {
  const finalized = session.status === 'finalized';
  const canReveal = session.reveal_policy === 'per_position' && !block.revealed;
  const ungraded = session.total_traces - session.labeled_traces;
  return (
    <Modal title={`Position ${positionNumber}: ${session.blind_mode ? 'rank and reveal' : 'ranking'}`} onClose={onClose}>
      <section className="space-y-2">
        <p className="text-muted">Optional: order the responses from best (1) to worst.</p>
        {block.reviews.length === 0 && <p>No responses for this position.</p>}
        <ul className="divide-y divide-line border-y border-line">
          {block.reviews.map(r => {
            const name = r.revealed ? r.model_id : r.blind_alias;
            return (
              <li key={r.review_id} className="py-2.5 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="font-semibold">{name}</div>
                  <div className="text-muted">
                    {r.verdict === null ? 'Not graded' : r.verdict === 'pass' ? 'You: pass' : 'You: fail'} · Code checks{' '}
                    {r.code_eval_passed ? 'passed' : 'failed'} · {plural(r.failure_mode_ids.length, 'failure mode')}
                  </div>
                </div>
                <div role="group" aria-label={`Rank of ${name}`} className="flex gap-1">
                  {Array.from({ length: block.reviews.length }, (_, i) => i + 1).map(rk => (
                    <button
                      key={rk}
                      type="button"
                      aria-pressed={r.rank_order === rk}
                      disabled={gradingLocked}
                      title={gradingLocked ? LOCKED_HINT : undefined}
                      onClick={() => onRank(r.review_id, rk)}
                      className={cx(
                        'min-w-8 py-1 rounded border font-medium tabular-nums disabled:opacity-50 disabled:cursor-not-allowed',
                        r.rank_order === rk ? 'bg-accent border-accent-ink text-white' : 'bg-inset border-line-strong hover:border-muted'
                      )}
                    >
                      {rk}
                    </button>
                  ))}
                </div>
              </li>
            );
          })}
        </ul>
        {canReveal && (
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <span className="text-muted max-w-[44ch]">Revealing shows the models for this position and locks its verdicts.</span>
            <Button onClick={onReveal}>Reveal this position</Button>
          </div>
        )}
      </section>

      <section className="pt-3 border-t border-line flex flex-wrap items-center justify-between gap-2">
        <div className="max-w-[44ch]">
          <h3 className="font-semibold">Whole session</h3>
          <p className="text-muted">
            {finalized
              ? 'Finalized. All models are visible.'
              : `${ungraded === 0 ? 'Everything is graded.' : `${plural(ungraded, 'response')} still ungraded.`} ${session.blind_mode ? 'Finalizing reveals every model and unlocks the full results and exports.' : 'Finalizing marks the session as finished.'}`}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={onOpenResults}>
            Open results
          </Button>
          {!finalized && (
            <Button variant={ungraded > 0 ? 'secondary' : 'primary'} onClick={onFinalize}>
              Finalize session
            </Button>
          )}
        </div>
      </section>
    </Modal>
  );
};
