import React from 'react';
import type { DatasetSplit, Interval, PassRateRow } from '../../types';
import { CARD, INSET, cx } from '../ui/primitives';

/** A 95% confidence interval in muted text, e.g. "[41–80]". */
const CI: React.FC<{ ci: Interval }> = ({ ci }) =>
  ci ? (
    <span className="text-slate-500 font-normal" title="95% confidence interval">
      [{ci[0]}–{ci[1]}]
    </span>
  ) : null;

/** A pass rate with its 95% interval underneath. */
export const Rate: React.FC<{ value: number; ci: Interval; strong?: boolean }> = ({ value, ci, strong }) => (
  <>
    <div className={strong ? 'font-bold text-emerald-400' : undefined}>{value}%</div>
    <div className="text-[11px]">
      <CI ci={ci} />
    </div>
  </>
);

/** Prompt mode, board format and prompt version of a configuration; `children` adds a line. */
export const ConfigCell: React.FC<{
  row: { prompt_mode: string; board_rep: string; prompt_label: string };
  children?: React.ReactNode;
}> = ({ row, children }) => (
  <td className="py-2.5 px-2 font-mono text-slate-300">
    <div>{row.prompt_mode}</div>
    <div className="text-slate-500">{row.board_rep}</div>
    {row.prompt_label && row.prompt_label !== 'built-in' && <div className="text-violet-300">prompt {row.prompt_label}</div>}
    {children}
  </td>
);

export const StatTile: React.FC<{
  label: string;
  value: React.ReactNode;
  valueClass: string;
  hint: string;
  mono?: boolean;
}> = ({ label, value, valueClass, hint, mono }) => (
  <div className={INSET}>
    <div className="text-slate-400">{label}</div>
    <div className={cx('text-lg font-mono font-bold', valueClass)}>{value}</div>
    <div className={cx('text-slate-500', mono && 'font-mono')}>{hint}</div>
  </div>
);

type Counts = { tp: number; fp: number; tn: number; fn: number; tpr: number | null; tnr: number | null };
const percent = (rate: number | null) => (rate === null ? 'N/A' : `${rate}%`);

/** Share of human FAILs the evaluator caught. */
export const TprTile: React.FC<{ label: string; m: Counts; valueClass: string }> = ({ label, m, valueClass }) => (
  <StatTile label={label} value={percent(m.tpr)} valueClass={valueClass} hint={`TP=${m.tp} / FN=${m.fn}`} mono />
);

/** Share of human PASSes the evaluator let through. */
export const TnrTile: React.FC<{ label: string; m: Counts; valueClass: string }> = ({ label, m, valueClass }) => (
  <StatTile label={label} value={percent(m.tnr)} valueClass={valueClass} hint={`TN=${m.tn} / FP=${m.fp}`} mono />
);

/** Blocker Pass-All and one more pass rate for each value of an experiment axis. */
export function AblationPanel<Row extends PassRateRow>({
  title,
  rows,
  name,
  second,
}: {
  title: string;
  rows: Row[];
  name: (row: Row) => string;
  second: { label: string; metric: 'code_eval_pass_rate' | 'human_pass_rate' };
}) {
  return (
    <div className={cx(CARD, 'p-4 space-y-2')}>
      <h3 className="text-sm font-semibold">{title}</h3>
      {rows.map(row => (
        <div key={name(row)} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 flex justify-between gap-3 font-mono">
          <span className="shrink-0">{name(row)}</span>
          <span className="text-right">
            Blocker Pass-All: <strong className="text-emerald-400">{row.blocker_pass_all_rate}%</strong> <CI ci={row.ci.blocker_pass_all_rate} /> · {second.label}:{' '}
            {row[second.metric]}% <CI ci={row.ci[second.metric]} />
          </span>
        </div>
      ))}
    </div>
  );
}

/** Traces where an evaluator and the human disagree. `model_id` is absent while a blind session is open. */
export function DisagreementList<Row extends { type: 'FP' | 'FN'; review_id: number; model_id?: string; dataset_split: DatasetSplit }>({
  title,
  rows,
  note,
  verdicts,
  details,
}: {
  title: string;
  rows: Row[];
  note?: (row: Row) => React.ReactNode;
  verdicts: (row: Row) => string;
  details?: (row: Row) => React.ReactNode;
}) {
  if (rows.length === 0) return null;
  return (
    <div className="space-y-1.5 pt-2 border-t border-slate-800">
      <div className="font-semibold text-slate-300">
        {title} ({rows.length})
      </div>
      {rows.map(row => (
        <div key={row.review_id} className="p-2.5 rounded bg-slate-950 border border-slate-800 space-y-1">
          <div className="flex flex-wrap justify-between gap-2">
            <span>
              <span className={`px-1.5 py-0.5 rounded font-mono font-bold mr-2 ${row.type === 'FN' ? 'bg-amber-950 text-amber-300' : 'bg-rose-950 text-rose-300'}`}>
                {row.type}
              </span>
              <span className="font-mono">{row.model_id}</span> [{row.dataset_split}]{note?.(row)}
            </span>
            <span className="font-mono text-slate-400">{verdicts(row)}</span>
          </div>
          {details?.(row)}
        </div>
      ))}
    </div>
  );
}
