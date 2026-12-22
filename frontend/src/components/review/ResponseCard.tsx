import React from 'react';
import type { CodeCheckItem, FailureModeData, GoldConcept, HoverInspect, MoveChoice, ResponseReviewData } from '../../types';
import { promptModeLabel, humanize, plural } from '../../utils/labels';
import { Badge, Button, Checkbox, Disclosure, FIELD, Kbd, Notice, RemoveButton, type Tone, cx } from '../ui/primitives';
import { LOCKED_HINT } from './BoardPanel';
import { MarkdownResponse } from './MarkdownResponse';
import { ProseTokens } from './ProseTokens';
import type { ProseRenderMode } from './ReviewToolbars';

interface Props {
  rev: ResponseReviewData;
  renderMode: ProseRenderMode;
  highlighted: boolean;
  gradingLocked: boolean;
  failureModes: FailureModeData[];
  concepts: GoldConcept[];
  onActivate: () => void;
  onVerdict: (verdict: 'pass' | 'fail') => void;
  onHover: (inspect: HoverInspect | null) => void;
  onSelectSpan: (text: string, clientX: number, clientY: number) => void;
  onDeleteAnnotation: (annotationId: number) => void;
  onInspectPrompt: () => void;
  onNoteBlur: (note: string) => void;
  onNonModelIssue: (value: boolean) => void;
  onToggleFailureMode: (fmId: number) => void;
  onToggleConcept: (conceptId: string) => void;
  onOpenFailureModes: () => void;
  /** Absent when every other response is graded. */
  onNextUngraded?: () => void;
  noteRef: (el: HTMLTextAreaElement | null) => void;
}

const VERDICT_BUTTONS = [
  { verdict: 'pass', label: '✓ Pass', key: 'P', on: 'bg-pass border-pass-ink text-white', off: 'hover:border-pass-ink' },
  { verdict: 'fail', label: '✕ Fail', key: 'F', on: 'bg-fail border-fail-ink text-white', off: 'hover:border-fail-ink' },
] as const;

/** One response, in reading order: what the code checks found, the text, your evidence and notes, your verdict. */
export const ResponseCard: React.FC<Props> = ({
  rev,
  renderMode,
  highlighted,
  gradingLocked,
  failureModes,
  concepts,
  onActivate,
  onVerdict,
  onHover,
  onSelectSpan,
  onDeleteAnnotation,
  onInspectPrompt,
  onNoteBlur,
  onNonModelIssue,
  onToggleFailureMode,
  onToggleConcept,
  onOpenFailureModes,
  onNextUngraded,
  noteRef,
}) => {
  const checks = rev.code_eval?.checks ?? [];
  const failed = checks.filter(c => !c.passed);
  const name = rev.revealed ? rev.model_id : rev.blind_alias;
  return (
    <article
      onClick={onActivate}
      aria-label={name ?? undefined}
      className={cx('bg-panel border rounded-xl min-w-0', highlighted ? 'border-accent-ink' : 'border-line')}
    >
      <div className="px-4 py-3 border-b border-line flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <h2 className="text-sm font-semibold break-all">{name}</h2>
        {rev.move_choice && <MoveChoiceBadge choice={rev.move_choice} />}
        <Badge tone={rev.code_eval_passed ? 'neutral' : 'warn'}>
          {rev.code_eval_passed ? 'Code checks passed' : `${plural(failed.length || rev.code_eval?.failed_count || 1, 'code check')} failed`}
        </Badge>
        {rev.revealed && (
          <span className="text-muted">
            {[
              rev.model_provider,
              rev.prompt_mode && promptModeLabel(rev.prompt_mode),
              rev.board_rep && humanize(rev.board_rep),
              rev.tokens_per_sec !== null && `${rev.tokens_per_sec} tok/s`,
              rev.cost_usd !== null && `$${rev.cost_usd.toFixed(3)}`,
            ].filter(Boolean).join(' · ')}
          </span>
        )}
      </div>

      <div className="p-4 space-y-5">
        {rev.error_message && (
          <Notice tone="fail" title="The provider returned an error">
            <span className="font-mono break-words">{rev.error_message}</span>
          </Notice>
        )}
        {!rev.error_message && !rev.response_text?.trim() && (
          <Notice tone="warn" title="The model gave no visible answer">
            {rev.thinking_trace && 'It used up its token limit while thinking. Raise Max tokens on Experiments, or read the thinking trace under Details below.'}
          </Notice>
        )}
        {failed.length > 0 && (
          <Notice tone="warn" title="Found by the code checks">
            <CheckList checks={failed} />
          </Notice>
        )}

        {rev.response_text && (
          <div>
            <div
              onMouseUp={e => {
                const sel = window.getSelection()?.toString().trim() || '';
                if (sel.length >= 4) onSelectSpan(sel, e.clientX, e.clientY);
              }}
              className="max-w-[78ch]"
            >
              {renderMode === 'rendered' ? (
                <MarkdownResponse text={rev.response_text} moveSpans={rev.move_spans || []} onHover={onHover} />
              ) : (
                <div className="text-sm leading-relaxed whitespace-pre-wrap font-mono text-soft">
                  <ProseTokens text={rev.response_text} moveSpans={rev.move_spans} onHover={onHover} />
                </div>
              )}
            </div>
            <p className="mt-3 text-muted">Hover a move to see it on the board. Select text to tag it as evidence.</p>
          </div>
        )}

        {rev.annotations.length > 0 && (
          <GradingField title={`Evidence (${rev.annotations.length})`}>
            <ul className="divide-y divide-line border-y border-line">
              {rev.annotations.map(a => (
                <li key={a.id} className="py-2 flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <Badge className="mr-2">{a.category}</Badge>
                    <span className="text-soft">“{a.selected_text}”</span>
                    {a.comment && <div className="text-muted mt-0.5">{a.comment}</div>}
                  </div>
                  <RemoveButton label={`Remove "${a.category}" evidence`} onClick={() => onDeleteAnnotation(a.id)} />
                </li>
              ))}
            </ul>
          </GradingField>
        )}

        <GradingField title="Notes" hint={<>What went wrong first, or what is good <Kbd>E</Kbd></>}>
          <textarea
            ref={noteRef}
            aria-label="Notes"
            rows={3}
            defaultValue={rev.open_coding_note}
            onBlur={e => onNoteBlur(e.target.value)}
            onKeyDown={e => {
              if (e.key === 'Escape' || (e.key === 'Enter' && (e.metaKey || e.ctrlKey))) e.currentTarget.blur();
            }}
            placeholder="In your own words. Saved when you leave the field."
            className={cx(FIELD, 'px-3 py-2')}
          />
          <Checkbox className="mt-1.5 text-soft" checked={rev.non_model_issue} onChange={e => onNonModelIssue(e.target.checked)}>
            Not the model’s fault (the prompt or the position is wrong)
          </Checkbox>
        </GradingField>

        <GradingField
          title="Failure modes"
          hint={
            failureModes.length > 0 && (
              <>
                <SeverityDot severity="blocker" /> blocker <SeverityDot severity="tolerable" /> tolerable
              </>
            )
          }
        >
          {failureModes.length === 0 ? (
            <p className="text-muted">
              None defined yet. Write notes on a few failures first, then{' '}
              <button type="button" onClick={onOpenFailureModes} className="underline text-accent-ink">
                group them into failure modes
              </button>
              .
            </p>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {failureModes.map(fm => (
                <FailureModeToggle key={fm.id} mode={fm} active={rev.failure_mode_ids.includes(fm.id)} onToggle={() => onToggleFailureMode(fm.id)} />
              ))}
            </div>
          )}
        </GradingField>

        {concepts.length > 0 && (
          <GradingField title="Key concepts" hint={`${rev.checked_concepts.length} of ${concepts.length} covered`}>
            <div className="space-y-1.5">
              {concepts.map(gc => (
                <Checkbox
                  key={gc.id}
                  className="flex text-soft"
                  checked={rev.checked_concepts.includes(gc.id)}
                  onChange={() => onToggleConcept(gc.id)}
                  disabled={gradingLocked}
                  title={gradingLocked ? LOCKED_HINT : undefined}
                >
                  {gc.text}
                </Checkbox>
              ))}
            </div>
          </GradingField>
        )}

        <TraceDetails rev={rev} checks={checks} onInspectPrompt={onInspectPrompt} />
      </div>

      {/* Stays on screen while a long response scrolls, so the verdict is always one click away. */}
      <div className="sticky bottom-0 rounded-b-xl px-4 py-3 border-t border-line-strong bg-panel flex flex-wrap items-center justify-between gap-2">
        <div role="group" aria-label={`Verdict for ${name}`} className="flex items-center gap-2">
          {VERDICT_BUTTONS.map(b => {
            const on = rev.verdict === b.verdict;
            return (
              <button
                key={b.verdict}
                type="button"
                aria-pressed={on}
                onClick={e => {
                  e.stopPropagation();
                  onVerdict(b.verdict);
                }}
                disabled={gradingLocked}
                title={gradingLocked ? LOCKED_HINT : on ? 'Click again to clear the verdict' : undefined}
                className={cx(
                  'px-4 py-2 rounded-lg border text-sm font-semibold inline-flex items-center gap-2 disabled:cursor-not-allowed',
                  on ? b.on : cx('bg-inset border-line-strong text-soft disabled:opacity-50', b.off)
                )}
              >
                {b.label}
                <Kbd>{b.key}</Kbd>
              </button>
            );
          })}
          {gradingLocked && <span className="text-muted">Locked after reveal</span>}
        </div>
        {onNextUngraded && (
          <Button
            variant={rev.verdict ? 'primary' : 'ghost'}
            onClick={e => {
              e.stopPropagation();
              onNextUngraded();
            }}
          >
            Next ungraded <Kbd>U</Kbd>
          </Button>
        )}
      </div>
    </article>
  );
};

const GradingField: React.FC<{ title: string; hint?: React.ReactNode; children: React.ReactNode }> = ({ title, hint, children }) => (
  <section>
    <div className="mb-1.5 flex flex-wrap items-baseline gap-x-2.5">
      <h3 className="font-semibold">{title}</h3>
      {hint && <span className="text-muted">{hint}</span>}
    </div>
    {children}
  </section>
);

export const SeverityDot: React.FC<{ severity: FailureModeData['severity'] }> = ({ severity }) => (
  <span
    aria-hidden
    className={cx('inline-block w-2 h-2 align-baseline', severity === 'blocker' ? 'bg-rose-400 rounded-[1px]' : 'bg-amber-400 rounded-full')}
  />
);

const FailureModeToggle: React.FC<{ mode: FailureModeData; active: boolean; onToggle: () => void }> = ({ mode, active, onToggle }) => (
  <button
    type="button"
    aria-pressed={active}
    title={[mode.severity === 'blocker' ? 'Blocker' : 'Tolerable', mode.definition].filter(Boolean).join(': ')}
    onClick={onToggle}
    className={cx(
      'px-2.5 py-1 rounded-full border font-medium text-left inline-flex items-center gap-1.5',
      active
        ? mode.severity === 'blocker'
          ? 'bg-fail-tint border-fail-ink text-fail-ink'
          : 'bg-warn-tint border-warn-ink text-warn-ink'
        : 'bg-inset border-line-strong text-soft hover:border-muted'
    )}
  >
    {active ? <span aria-hidden>✓</span> : <SeverityDot severity={mode.severity} />}
    {mode.name}
  </button>
);

/** The play a blind move-selection response committed to, and its engine equity loss. */
const MoveChoiceBadge: React.FC<{ choice: MoveChoice }> = ({ choice }) => {
  const loss = choice.equity_loss;
  const tone: Tone =
    choice.status === 'best'
      ? 'pass'
      : choice.status === 'illegal' || choice.status === 'missing' || choice.blunder
      ? 'fail'
      : 'warn';
  const detail =
    choice.status === 'best'
      ? 'best play'
      : choice.status === 'illegal'
      ? 'illegal'
      : choice.status === 'missing'
      ? 'no MOVE: line'
      : loss === null
      ? 'not scored'
      : `loses ${choice.lower_bound ? 'at least ' : ''}${loss.toFixed(3)}${choice.rank ? ` (#${choice.rank})` : ' (not in the engine’s list)'}`;
  return (
    <Badge tone={tone} title="The play on the response's MOVE: line and its equity loss against the engine's best play">
      <span className="font-mono">{choice.chosen ?? 'No move'}</span> {detail}
    </Badge>
  );
};

const CheckList: React.FC<{ checks: CodeCheckItem[] }> = ({ checks }) => (
  <ul className="space-y-1">
    {checks.map(c => (
      <li key={c.id} className="flex items-start gap-2" title={c.id}>
        <span className={cx('font-bold', c.passed ? 'text-pass-ink' : 'text-fail-ink')}>
          <span aria-hidden>{c.passed ? '✓' : '✕'}</span>
          <span className="sr-only">{c.passed ? 'Passed' : 'Failed'}</span>
        </span>
        <span className="min-w-0">
          <span className="font-medium text-ink">{c.name}</span>
          {c.details && <span className="text-soft">: {c.details}</span>}
        </span>
      </li>
    ))}
  </ul>
);

/** All code checks, the prompt and the thinking trace (Hamel: keep the full trace accessible but collapsed). */
const TraceDetails: React.FC<{ rev: ResponseReviewData; checks: CodeCheckItem[]; onInspectPrompt: () => void }> = ({ rev, checks, onInspectPrompt }) => (
  <Disclosure summary="Details: all code checks, prompt and thinking trace" className="pt-4 border-t border-line">
    <div className="space-y-4">
      <CheckList checks={checks} />
      {rev.revealed ? (
        <Button variant="secondary" size="sm" onClick={onInspectPrompt}>
          Show the exact prompt
        </Button>
      ) : (
        <p className="text-muted">The prompt, the thinking trace, speed and cost could give the model away, so they stay hidden until you reveal it.</p>
      )}
      {rev.thinking_trace && (
        <div>
          <h4 className="font-semibold mb-1">Thinking trace</h4>
          <div className="max-h-96 overflow-y-auto rounded-lg border border-line bg-inset p-3 font-mono text-soft whitespace-pre-wrap">{rev.thinking_trace}</div>
        </div>
      )}
    </div>
  </Disclosure>
);
