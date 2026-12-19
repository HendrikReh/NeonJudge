import React from 'react';
import type { FailureModeData, HoverInspect, MoveChoice, ResponseReviewData } from '../../types';
import { tokenizeBackgammonProse } from '../board/moveTokenParser';
import { LOCKED_HINT } from './BoardPanel';
import { MarkdownResponse } from './MarkdownResponse';
import type { ProseRenderMode } from './ReviewToolbars';

interface Props {
  rev: ResponseReviewData;
  renderMode: ProseRenderMode;
  highlighted: boolean;
  gradingLocked: boolean;
  failureModes: FailureModeData[];
  detailsExpanded: boolean;
  onToggleDetails: () => void;
  onActivate: () => void;
  onVerdict: (verdict: 'pass' | 'fail') => void;
  onHover: (inspect: HoverInspect | null) => void;
  onSelectSpan: (text: string, clientX: number, clientY: number) => void;
  onDeleteAnnotation: (annotationId: number) => void;
  onInspectPrompt: () => void;
  onNoteBlur: (note: string) => void;
  onNonModelIssue: (value: boolean) => void;
  onToggleFailureMode: (fmId: number) => void;
  noteRef: (el: HTMLTextAreaElement | null) => void;
}

const VERDICT_BUTTONS = [
  { verdict: 'pass', label: '✓ PASS (P)', on: 'bg-emerald-600/30 border-emerald-500 text-emerald-200', hover: 'hover:border-emerald-500' },
  { verdict: 'fail', label: '✕ FAIL (F)', on: 'bg-rose-600/30 border-rose-500 text-rose-200', hover: 'hover:border-rose-500' },
] as const;

/** One blinded trace: binary verdict, cross-highlighted prose, evidence spans, journal and failure modes. */
export const ResponseCard: React.FC<Props> = ({
  rev,
  renderMode,
  highlighted,
  gradingLocked,
  failureModes,
  detailsExpanded,
  onToggleDetails,
  onActivate,
  onVerdict,
  onHover,
  onSelectSpan,
  onDeleteAnnotation,
  onInspectPrompt,
  onNoteBlur,
  onNonModelIssue,
  onToggleFailureMode,
  noteRef,
}) => {
  return (
    <article
      onClick={onActivate}
      className={`bg-slate-900 border rounded-xl overflow-hidden ${highlighted ? 'border-sky-500' : 'border-slate-800'}`}
    >
      {/* Card Header: Blind Alias + Code Eval Badge + Binary PASS/FAIL */}
      <div className="px-4 py-2.5 border-b border-slate-800 bg-slate-950/60 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-semibold">
            {rev.revealed ? `${rev.model_id} (${rev.model_provider})` : rev.blind_alias}
          </span>
          <span
            className={`px-2 py-0.5 rounded font-mono font-semibold ${
              rev.code_eval_passed
                ? 'bg-emerald-950 text-emerald-300 border border-emerald-800'
                : 'bg-rose-950 text-rose-300 border border-rose-800'
            }`}
          >
            Code Evals: {rev.code_eval_passed ? 'PASS' : `FAIL (${rev.code_eval?.failed_count || 1})`}
          </span>
          {rev.move_choice && <MoveChoiceBadge choice={rev.move_choice} />}
          {rev.revealed && (
            <span className="font-mono text-slate-400">
              {rev.prompt_mode} · {rev.board_rep} · {rev.tokens_per_sec} tok/s · ${rev.cost_usd?.toFixed(3)}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {VERDICT_BUTTONS.map(b => (
            <button
              key={b.verdict}
              onClick={e => { e.stopPropagation(); onVerdict(b.verdict); }}
              disabled={gradingLocked}
              title={gradingLocked ? LOCKED_HINT : undefined}
              className={`px-3 py-1 rounded-lg border font-semibold transition disabled:opacity-50 disabled:cursor-not-allowed ${
                rev.verdict === b.verdict ? b.on : `bg-slate-950 border-slate-700 text-slate-300 ${b.hover}`
              }`}
            >
              {b.label}
            </button>
          ))}
        </div>
      </div>

      <div className="p-4 space-y-3">
        {rev.error_message && (
          <div className="px-3 py-2 rounded-lg bg-rose-950/60 border border-rose-800 text-rose-200 text-xs font-mono">
            Provider error: {rev.error_message}
          </div>
        )}
        {!rev.error_message && !rev.response_text?.trim() && (
          <div className="px-3 py-2 rounded-lg bg-amber-950/50 border border-amber-800 text-amber-200 text-xs">
            {rev.thinking_trace ? (
              <>Empty final response — the model spent its <span className="font-mono">max_tokens</span> budget inside the hidden thinking trace (open Trace Details below or raise Max Tokens in Experiment Runner).</>
            ) : (
              'Empty final response — the model emitted no visible answer.'
            )}
          </div>
        )}
        {/* Rendered Markdown or Raw .md Prose with Cross-Highlighting + Inline Text Selection */}
        <div
          onMouseUp={e => {
            const sel = window.getSelection()?.toString().trim() || '';
            if (sel.length >= 4) onSelectSpan(sel, e.clientX, e.clientY);
          }}
          className="p-3.5 rounded-lg bg-slate-950 border border-slate-800"
        >
          {!rev.response_text ? (
            <span className="text-sm text-slate-500 italic">(Empty response)</span>
          ) : renderMode === 'rendered' ? (
            <MarkdownResponse text={rev.response_text} moveSpans={rev.move_spans || []} onHover={onHover} />
          ) : (
            <div className="text-sm leading-relaxed whitespace-pre-wrap font-mono text-slate-200">
              {tokenizeBackgammonProse(rev.response_text, rev.move_spans).map((seg, i) =>
                seg.kind === 'token' && seg.inspect ? (
                  <span
                    key={i}
                    onMouseEnter={() => onHover(seg.inspect!)}
                    onMouseLeave={() => onHover(null)}
                    className={`bg-token-chip ${seg.inspect.type === 'illegal' ? 'illegal' : ''}`}
                  >
                    {seg.text}
                  </span>
                ) : (
                  <React.Fragment key={i}>{seg.text}</React.Fragment>
                )
              )}
            </div>
          )}
        </div>

        {/* Inline Span Annotations */}
        {rev.annotations.length > 0 && (
          <div className="space-y-1.5">
            <div className="font-semibold text-slate-400">Inline Span Evidence ({rev.annotations.length})</div>
            {rev.annotations.map(a => (
              <div key={a.id} className="flex items-start justify-between gap-2 p-2 rounded-lg bg-slate-950 border border-slate-800">
                <div>
                  <span className="px-1.5 py-0.5 rounded bg-slate-800 font-semibold mr-1.5">{a.category}</span>
                  <span className="italic text-slate-300">"{a.selected_text}"</span>
                  {a.comment && <div className="text-slate-400 mt-0.5">{a.comment}</div>}
                </div>
                <button onClick={() => onDeleteAnnotation(a.id)} className="text-slate-500 hover:text-rose-400">
                  ✕
                </button>
              </div>
            ))}
          </div>
        )}

        <TraceDetails rev={rev} expanded={detailsExpanded} onToggle={onToggleDetails} onInspectPrompt={onInspectPrompt} />

        {/* Open Coding Journal (Hamel Stage 1) */}
        <div className="space-y-1.5">
          <div className="flex items-center justify-between">
            <label className="font-semibold">Open Coding Journal (first/primary failure or nuance) [E]</label>
            <label className="inline-flex items-center gap-1.5 text-slate-400 cursor-pointer">
              <input
                type="checkbox"
                checked={rev.non_model_issue}
                onChange={e => onNonModelIssue(e.target.checked)}
                className="accent-amber-500"
              />
              Non-model / prompt issue
            </label>
          </div>
          <textarea
            ref={noteRef}
            rows={2}
            defaultValue={rev.open_coding_note}
            onBlur={e => onNoteBlur(e.target.value)}
            placeholder="Journal what looks wrong (or great) from a backgammon coach's perspective. Select text above to tag exact spans."
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs focus:outline-none focus:border-sky-500"
          />
        </div>

        {/* Emergent Failure Taxonomy Pills (Hamel Stage 2 Axial Coding) */}
        <div className="space-y-1.5">
          <div className="font-semibold text-slate-300">
            Emergent Failure Modes <span className="font-normal text-slate-500">(defined in Axial Coding Studio)</span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {failureModes.map(fm => {
              const active = rev.failure_mode_ids.includes(fm.id);
              return (
                <button
                  key={fm.id}
                  onClick={() => onToggleFailureMode(fm.id)}
                  className={`px-2.5 py-1 rounded-full border font-medium transition ${
                    active
                      ? fm.severity === 'blocker'
                        ? 'bg-rose-900/60 border-rose-500 text-rose-100'
                        : 'bg-amber-900/60 border-amber-500 text-amber-100'
                      : 'bg-slate-950 border-slate-700 text-slate-400 hover:border-slate-500'
                  }`}
                >
                  {active ? '✓ ' : ''}{fm.name} ({fm.severity})
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </article>
  );
};

/** The play a blind move-selection response committed to, and its engine equity loss. */
const MoveChoiceBadge: React.FC<{ choice: MoveChoice }> = ({ choice }) => {
  const loss = choice.equity_loss;
  const tone =
    choice.status === 'best'
      ? 'bg-emerald-950 text-emerald-300 border-emerald-800'
      : choice.status === 'illegal' || choice.status === 'missing' || choice.blunder
      ? 'bg-rose-950 text-rose-300 border-rose-800'
      : 'bg-amber-950 text-amber-300 border-amber-800';
  const detail =
    choice.status === 'best'
      ? 'best play'
      : choice.status === 'illegal'
      ? 'illegal'
      : choice.status === 'missing'
      ? 'no MOVE: line'
      : loss === null
      ? 'not scored'
      : `${choice.lower_bound ? '≥ ' : ''}−${loss.toFixed(3)}${choice.rank ? ` (#${choice.rank})` : ' (unlisted)'}`;
  return (
    <span
      className={`px-2 py-0.5 rounded font-mono font-semibold border ${tone}`}
      title="Blind move selection: the play on the MOVE: line and its equity loss against the engine's best play"
    >
      Move: {choice.chosen ?? '—'} · {detail}
    </span>
  );
};

/** Collapsible code assertions + thinking trace (Hamel: keep the full trace accessible but collapsed). */
const TraceDetails: React.FC<{
  rev: ResponseReviewData;
  expanded: boolean;
  onToggle: () => void;
  onInspectPrompt: () => void;
}> = ({ rev, expanded, onToggle, onInspectPrompt }) => (
  <div className="rounded-lg border border-slate-800 overflow-hidden">
    <div className="px-3 py-1.5 bg-slate-950/70 flex items-center justify-between">
      <button onClick={onToggle} className="font-medium text-slate-300 hover:text-white">
        {expanded ? '▾ Hide' : '▸ Expand'} Trace Details (Code Assertions + Thinking Trace)
      </button>
      <button
        onClick={onInspectPrompt}
        disabled={!rev.revealed}
        title={rev.revealed ? undefined : 'Hidden until reveal: the LLM input shows prompt mode and board format.'}
        className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 disabled:opacity-50 disabled:cursor-not-allowed"
      >
        Inspect LLM Input
      </button>
    </div>
    {expanded && (
      <div className="p-3 bg-slate-950 space-y-2 border-t border-slate-800">
        {(rev.code_eval?.checks || []).map(chk => (
          <div key={chk.id} className="flex items-start gap-2">
            <span className={`font-mono font-bold ${chk.passed ? 'text-emerald-400' : 'text-rose-400'}`}>
              [{chk.passed ? 'PASS' : 'FAIL'}]
            </span>
            <div>
              <span className="font-mono text-slate-200">{chk.id}</span> —{' '}
              <span className="text-slate-400">{chk.details}</span>
            </div>
          </div>
        ))}
        {!rev.revealed && (
          <div className="pt-2 border-t border-slate-800 text-slate-500 italic">
            Thinking trace, LLM input and telemetry are hidden until this position is revealed.
          </div>
        )}
        {rev.thinking_trace && (
          <div className="pt-2 border-t border-slate-800 font-mono text-slate-400 whitespace-pre-wrap">
            <div className="font-sans font-semibold text-slate-300 mb-1">Hidden Thinking Trace</div>
            {rev.thinking_trace}
          </div>
        )}
      </div>
    )}
  </div>
);
