import React from 'react';
import type { LeaderboardRow, MoveSelectionStats } from '../../types';
import { CARD, cx } from '../ui/primitives';
import { ConfigCell, Rate } from './stats';

type MoveSelectionRow = LeaderboardRow & { move_selection: MoveSelectionStats };
const hasMoveSelection = (row: LeaderboardRow): row is MoveSelectionRow => row.move_selection !== null;

/** Blind move selection per configuration: did the model find the engine's play, and how much did it give up? */
export const MoveSelectionTable: React.FC<{ leaderboard: LeaderboardRow[] }> = ({ leaderboard }) => {
  const rows = leaderboard.filter(hasMoveSelection);
  if (rows.length === 0) return null;
  return (
    <div className={cx(CARD, 'overflow-hidden')}>
      <div className="px-4 py-2.5 border-b border-slate-800 flex justify-between items-center">
        <h3 className="text-sm font-semibold">Blind Move Selection (Scored by Engine Equity Loss)</h3>
        <span className="text-slate-400">
          Blunder = loss ≥ {rows[0].move_selection.blunder_threshold.toFixed(3)}, an illegal play or no MOVE: line
        </span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="bg-slate-950/70 border-b border-slate-800 text-slate-400">
              <th className="py-2 px-3">Model / Provider</th>
              <th className="py-2 px-2">Prompt / Rep</th>
              <th className="py-2 px-2 text-right">Choices</th>
              <th className="py-2 px-2 text-right">Best Play %</th>
              <th className="py-2 px-2 text-right" title="Mean over legal, scored choices; unlisted plays count with their lower bound">
                Avg Equity Loss
              </th>
              <th className="py-2 px-2 text-right">Blunder Rate</th>
              <th className="py-2 px-3 text-right">Illegal / Missing</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => {
              const ms = row.move_selection;
              return (
                <tr key={i} className="border-b border-slate-800/70">
                  <td className="py-2.5 px-3">
                    <div className="font-mono font-semibold text-slate-100">{row.model_id}</div>
                    <div className="text-slate-400">{row.provider}</div>
                  </td>
                  <ConfigCell row={row} />
                  <td className="py-2.5 px-2 text-right font-mono">{ms.choices}</td>
                  <td className="py-2.5 px-2 text-right font-mono">{ms.best_rate}%</td>
                  <td className="py-2.5 px-2 text-right font-mono font-bold">
                    {ms.avg_equity_loss === null ? '—' : ms.avg_equity_loss.toFixed(3)}
                  </td>
                  <td className="py-2.5 px-2 text-right font-mono">
                    <Rate value={ms.blunder_rate} ci={ms.blunder_rate_ci} />
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono text-slate-400">
                    {ms.illegal_rate}% / {ms.missing_rate}%
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
};
