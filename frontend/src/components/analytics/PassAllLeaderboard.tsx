import React from 'react';
import type { LeaderboardRow } from '../../types';
import { CARD, cx } from '../ui/primitives';
import { ConfigCell, Rate } from './stats';

export const PassAllLeaderboard: React.FC<{ rows: LeaderboardRow[] }> = ({ rows }) => (
  <div className={cx(CARD, 'overflow-hidden')}>
    <div className="px-4 py-2.5 border-b border-slate-800 flex justify-between items-center">
      <h3 className="text-sm font-semibold">Pass-All Leaderboard (Binary Outcomes — No Likert Composites)</h3>
      <span className="text-slate-400">Blocker Pass-All = Human PASS + All Code Evals PASS + 0 Blocker Failure Modes</span>
    </div>
    <div className="overflow-x-auto">
      <table className="w-full text-left border-collapse">
        <thead>
          <tr className="bg-slate-950/70 border-b border-slate-800 text-slate-400">
            <th className="py-2 px-3">Model / Provider</th>
            <th className="py-2 px-2">Prompt / Rep</th>
            <th className="py-2 px-2 text-right" title="Point estimate with its 95% confidence interval underneath">Human Pass %</th>
            <th className="py-2 px-2 text-right">Blocker Pass-All %</th>
            <th className="py-2 px-2 text-right">Full Pass-All %</th>
            <th className="py-2 px-2 text-right">Code Evals %</th>
            <th className="py-2 px-2 text-right">Concepts Hit %</th>
            <th className="py-2 px-3 text-right">Speed / Cost per 100</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className="border-b border-slate-800/70">
              <td className="py-2.5 px-3">
                <div className="font-mono font-semibold text-slate-100">{row.model_id}</div>
                <div className="text-slate-400">
                  {row.provider} · {row.labeled}/{row.total} labeled
                  {row.samples_per_item > 1 && ` · ${row.items} pos × ${row.samples_per_item} samples`}
                </div>
              </td>
              <ConfigCell row={row}>
                {row.framing_mode === 'choose_move' && <div className="text-amber-300">find the move (blind)</div>}
              </ConfigCell>
              <td className="py-2.5 px-2 text-right font-mono">
                <Rate value={row.human_pass_rate} ci={row.ci.human_pass_rate} />
              </td>
              <td className="py-2.5 px-2 text-right font-mono">
                <Rate value={row.blocker_pass_all_rate} ci={row.ci.blocker_pass_all_rate} strong />
              </td>
              <td className="py-2.5 px-2 text-right font-mono">
                <Rate value={row.full_pass_all_rate} ci={row.ci.full_pass_all_rate} />
              </td>
              <td className="py-2.5 px-2 text-right font-mono">
                <Rate value={row.code_eval_pass_rate} ci={row.ci.code_eval_pass_rate} />
              </td>
              <td className="py-2.5 px-2 text-right font-mono">{row.concepts_hit_pct}%</td>
              <td className="py-2.5 px-3 text-right font-mono text-slate-300">
                {row.avg_tps} tok/s
                <div className="text-slate-500">${row.cost_per_100_usd.toFixed(2)} / 100</div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  </div>
);
