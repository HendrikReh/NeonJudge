import React from 'react';
import type { LeaderboardRow } from '../../types';
import { Section, cx } from '../ui/primitives';
import { ConfigCell, HEAD_ROW, NoData, ROW, Rate, TD, TH } from './stats';

export const PassAllLeaderboard: React.FC<{ rows: LeaderboardRow[] }> = ({ rows }) => (
  <Section
    flush
    title="Configurations compared"
    description="Blocker pass-all is the number to go by: you graded it pass, all code checks passed, and it has no blocker failure mode. The bands are 95% confidence intervals; if two overlap a lot, the difference may be chance."
  >
    <div className="overflow-x-auto">
      <table className="w-full text-left border-collapse">
        <thead>
          <tr className={HEAD_ROW}>
            <th className={cx(TH, 'pl-4')}>Configuration</th>
            <th className={cx(TH, 'text-right')}>Graded</th>
            <th className={cx(TH, 'text-right')}>Blocker pass-all</th>
            <th className={cx(TH, 'text-right')} title="Blocker pass-all, and no tolerable failure mode either">Full pass-all</th>
            <th className={cx(TH, 'text-right')}>Your pass rate</th>
            <th className={cx(TH, 'text-right')}>Code checks passed</th>
            <th className={cx(TH, 'text-right')} title="Share of the key concepts you ticked as covered">Key concepts</th>
            <th className={cx(TH, 'text-right')}>Speed</th>
            <th className={cx(TH, 'pr-4 text-right')}>Cost per 100</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className={ROW}>
              <ConfigCell row={row}>
                {row.framing_mode === 'choose_move' && <div className="text-muted">Find the best play</div>}
              </ConfigCell>
              <td className={cx(TD, 'text-right tabular-nums')}>
                {row.labeled}/{row.total}
                {row.samples_per_item > 1 && (
                  <div className="text-muted whitespace-nowrap">
                    {row.items} pos × {row.samples_per_item}
                  </div>
                )}
              </td>
              <td className={cx(TD, 'text-right')}>
                <Rate value={row.blocker_pass_all_rate} ci={row.ci.blocker_pass_all_rate} n={row.labeled} strong track />
              </td>
              <td className={cx(TD, 'text-right')}>
                <Rate value={row.full_pass_all_rate} ci={row.ci.full_pass_all_rate} n={row.labeled} />
              </td>
              <td className={cx(TD, 'text-right')}>
                <Rate value={row.human_pass_rate} ci={row.ci.human_pass_rate} n={row.labeled} />
              </td>
              <td className={cx(TD, 'text-right')}>
                <Rate value={row.code_eval_pass_rate} ci={row.ci.code_eval_pass_rate} n={row.total} noData="No responses" />
              </td>
              <td className={cx(TD, 'text-right tabular-nums')}>{row.labeled === 0 ? <NoData /> : `${row.concepts_hit_pct}%`}</td>
              <td className={cx(TD, 'text-right tabular-nums text-soft whitespace-nowrap')}>{row.avg_tps} tok/s</td>
              <td className={cx(TD, 'pr-4 text-right tabular-nums text-soft')}>${row.cost_per_100_usd.toFixed(2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  </Section>
);
