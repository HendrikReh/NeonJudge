import React from 'react';
import type { ConfusionMatrix, DatasetSplit, Interval, PassRateRow, SplitKey } from '../../types';
import { humanize, promptModeLabel } from '../../utils/labels';
import { Badge, Disclosure, INSET, Section, SegmentedControl, cx } from '../ui/primitives';

export const TH = 'py-2 px-2 font-medium align-bottom';
export const TD = 'py-2.5 px-2 align-top';
export const ROW = 'border-b border-line last:border-0';
export const HEAD_ROW = 'border-b border-line text-muted';

const ciText = (ci: Interval) => (ci ? `${ci[0]}–${ci[1]}%` : '');

/** Shown where a rate has nothing to be a share of, so that "no data" never looks like 0%. */
export const NoData: React.FC<{ why?: string }> = ({ why = 'Nothing graded yet' }) => (
  <span className="text-muted" title={why}>
    —<span className="sr-only"> {why}</span>
  </span>
);

/** The value as a mark on a 0–100% track, with its 95% interval as a band around it. */
const IntervalTrack: React.FC<{ value: number; ci: Interval }> = ({ value, ci }) => (
  <span aria-hidden className="relative block h-2 my-1 w-24 ml-auto">
    <span className="absolute inset-x-0 top-[3px] h-0.5 rounded bg-raised" />
    {ci && <span className="absolute top-[2px] h-1 rounded bg-accent-hover/60" style={{ left: `${ci[0]}%`, width: `${Math.max(1, ci[1] - ci[0])}%` }} />}
    <span className="absolute top-0 w-1 h-2 -ml-0.5 rounded-sm bg-ink" style={{ left: `${value}%` }} />
  </span>
);

/** A pass rate over `n` responses with its 95% interval underneath; a dash when `n` is 0. */
export const Rate: React.FC<{ value: number; ci: Interval; n: number; strong?: boolean; track?: boolean; noData?: string }> = ({
  value,
  ci,
  n,
  strong,
  track,
  noData,
}) => {
  if (n === 0) return <NoData why={noData} />;
  return (
    <div className="tabular-nums" title={ci ? `95% confidence interval: ${ciText(ci)}` : undefined}>
      <div className={strong ? 'font-semibold' : undefined}>{value}%</div>
      {track && <IntervalTrack value={value} ci={ci} />}
      {ci && <div className="text-muted whitespace-nowrap">{ciText(ci)}</div>}
    </div>
  );
};

/** Model, provider and what was varied: the row label of every per-configuration table. */
export const ConfigCell: React.FC<{
  row: { model_id: string; provider: string; prompt_mode: string; board_rep: string; prompt_label: string };
  children?: React.ReactNode;
}> = ({ row, children }) => (
  <td className={cx(TD, 'pl-4 min-w-52')}>
    <div className="font-semibold break-words">{row.model_id}</div>
    <div className="text-soft">
      {promptModeLabel(row.prompt_mode)} · {humanize(row.board_rep)}
    </div>
    <div className="text-muted">
      {row.provider}
      {row.prompt_label && row.prompt_label !== 'built-in' && ` · prompt ${row.prompt_label}`}
    </div>
    {children}
  </td>
);

export const StatTile: React.FC<{ label: string; value: React.ReactNode; hint: string }> = ({ label, value, hint }) => (
  <div className={INSET}>
    <dt className="text-soft font-medium">{label}</dt>
    <dd>
      <div className="mt-0.5 text-xl font-semibold tabular-nums">{value}</div>
      <div className="text-muted">{hint}</div>
    </dd>
  </div>
);

type Counts = { tp: number; fp: number; tn: number; fn: number; tpr: number | null; tnr: number | null };

/** Share of human FAILs the evaluator caught. */
export const TprTile: React.FC<{ label: string; m: Counts }> = ({ label, m }) => (
  <StatTile
    label={label}
    value={m.tpr === null ? '—' : `${m.tpr}%`}
    hint={m.tpr === null ? 'You failed no response in this split' : `Caught ${m.tp} of your ${m.tp + m.fn} fails`}
  />
);

/** Share of human PASSes the evaluator let through. */
export const TnrTile: React.FC<{ label: string; m: Counts }> = ({ label, m }) => (
  <StatTile
    label={label}
    value={m.tnr === null ? '—' : `${m.tnr}%`}
    hint={m.tnr === null ? 'You passed no response in this split' : `Agreed with ${m.tn} of your ${m.tn + m.fp} passes`}
  />
);

/** Which dataset split the evaluator numbers are for. */
export const SplitPicker: React.FC<{ split: SplitKey; onSplit: (split: SplitKey) => void }> = ({ split, onSplit }) => (
  <SegmentedControl
    label="Dataset split"
    value={split}
    onChange={onSplit}
    options={[
      { value: 'all', label: 'All' },
      { value: 'train', label: 'Train' },
      { value: 'dev', label: 'Dev' },
      { value: 'test', label: 'Test' },
    ]}
  />
);

/** Pass rates for each value of one experiment axis. */
export function AblationPanel<Row extends PassRateRow>({
  title,
  description,
  rows,
  name,
}: {
  title: string;
  description: string;
  rows: Row[];
  name: (row: Row) => string;
}) {
  return (
    <Section flush title={title} description={description}>
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className={HEAD_ROW}>
              <th className={cx(TH, 'pl-4')}>Variant</th>
              <th className={cx(TH, 'text-right')}>Blocker pass-all</th>
              <th className={cx(TH, 'text-right')}>Your pass rate</th>
              <th className={cx(TH, 'pr-4 text-right')}>Code checks passed</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(row => (
              <tr key={name(row)} className={ROW}>
                <td className={cx(TD, 'pl-4')}>
                  <div className="font-medium">{name(row)}</div>
                  <div className="text-muted tabular-nums">
                    {row.labeled} of {row.total} graded
                  </div>
                </td>
                <td className={cx(TD, 'text-right')}>
                  <Rate value={row.blocker_pass_all_rate} ci={row.ci.blocker_pass_all_rate} n={row.labeled} strong track />
                </td>
                <td className={cx(TD, 'text-right')}>
                  <Rate value={row.human_pass_rate} ci={row.ci.human_pass_rate} n={row.labeled} />
                </td>
                <td className={cx(TD, 'pr-4 text-right')}>
                  <Rate value={row.code_eval_pass_rate} ci={row.ci.code_eval_pass_rate} n={row.total} noData="No responses" />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

/**
 * Responses where an evaluator and the human disagree. `model_id` is absent while a blind session is open.
 * The API sends a capped sample, so `matrix` supplies the real totals.
 */
export function DisagreementList<Row extends { type: 'FP' | 'FN'; review_id: number; model_id?: string; dataset_split: DatasetSplit; open_coding_note: string }>({
  matrix,
  evaluator,
  details,
}: {
  matrix: ConfusionMatrix<Row>;
  /** "the code checks", "the judge": completes the sentences below. */
  evaluator: string;
  details?: (row: Row) => React.ReactNode;
}) {
  const rows = matrix.disagreements;
  if (rows.length === 0) return null;
  const groups = [
    { type: 'FN' as const, total: matrix.fn, title: `Missed: you failed it, ${evaluator} passed it` },
    { type: 'FP' as const, total: matrix.fp, title: `False alarm: you passed it, ${evaluator} failed it` },
  ];
  return (
    <div className="space-y-3 pt-3 border-t border-line">
      {groups.map(g => {
        const list = rows.filter(r => r.type === g.type);
        if (list.length === 0) return null;
        return (
          <Disclosure key={g.type} summary={`${g.title} (${list.length < g.total ? `showing ${list.length} of ${g.total}` : g.total})`} defaultOpen={list.length <= 5}>
            <ul className="divide-y divide-line border-y border-line">
              {list.map(row => (
                <li key={row.review_id} className="py-2.5 space-y-1 max-w-[95ch]">
                  <div className="flex flex-wrap items-center gap-2">
                    {row.model_id && <span className="font-medium">{row.model_id}</span>}
                    <Badge>{row.dataset_split}</Badge>
                  </div>
                  <p className="text-soft">
                    <span className="text-muted">Your note:</span> {row.open_coding_note || 'none'}
                  </p>
                  {details?.(row)}
                </li>
              ))}
            </ul>
          </Disclosure>
        );
      })}
    </div>
  );
}
