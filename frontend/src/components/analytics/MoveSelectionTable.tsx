import React from 'react';
import type { LeaderboardRow, MoveSelectionStats } from '../../types';
import { Section, cx } from '../ui/primitives';
import { ConfigCell, HEAD_ROW, ROW, Rate, TD, TH } from './stats';

type MoveSelectionRow = LeaderboardRow & { move_selection: MoveSelectionStats };
const hasMoveSelection = (row: LeaderboardRow): row is MoveSelectionRow => row.move_selection !== null;

/** Blind move selection per configuration: did the model find the engine's play, and how much did it give up? */
export const MoveSelectionTable: React.FC<{ leaderboard: LeaderboardRow[] }> = ({ leaderboard }) => {
  const rows = leaderboard.filter(hasMoveSelection);
  if (rows.length === 0) return null;
  return (
    <Section
      flush
      title="Finding the best play"
      description={`Scored by the engine, not by you. A blunder loses at least ${rows[0].move_selection.blunder_threshold.toFixed(3)} equity, is illegal, or names no move.`}
    >
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className={HEAD_ROW}>
              <th className={cx(TH, 'pl-4')}>Configuration</th>
              <th className={cx(TH, 'text-right')}>Answers</th>
              <th className={cx(TH, 'text-right')}>Best play found</th>
              <th className={cx(TH, 'text-right')} title="Mean over legal, scored choices; plays outside the engine's list count with their lower bound">
                Average equity loss
              </th>
              <th className={cx(TH, 'text-right')}>Blunders</th>
              <th className={cx(TH, 'text-right')}>Illegal</th>
              <th className={cx(TH, 'pr-4 text-right')} title="No MOVE: line in the response">No move named</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => {
              const ms = row.move_selection;
              return (
                <tr key={i} className={ROW}>
                  <ConfigCell row={row} />
                  <td className={cx(TD, 'text-right tabular-nums')}>{ms.choices}</td>
                  <td className={cx(TD, 'text-right tabular-nums')}>{ms.best_rate}%</td>
                  <td className={cx(TD, 'text-right tabular-nums font-semibold')}>{ms.avg_equity_loss === null ? '—' : ms.avg_equity_loss.toFixed(3)}</td>
                  <td className={cx(TD, 'text-right')}>
                    <Rate value={ms.blunder_rate} ci={ms.blunder_rate_ci} n={ms.choices} noData="No answers" track />
                  </td>
                  <td className={cx(TD, 'text-right tabular-nums text-soft')}>{ms.illegal_rate}%</td>
                  <td className={cx(TD, 'pr-4 text-right tabular-nums text-soft')}>{ms.missing_rate}%</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Section>
  );
};
