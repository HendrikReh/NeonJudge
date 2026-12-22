import React from 'react';
import type { ArchetypeRow } from '../../types';
import { Section, cx } from '../ui/primitives';
import { HEAD_ROW, NoData, ROW, Rate, TD, TH } from './stats';

/** Blocker pass-all per archetype tag and model, with intervals (few positions per tag => wide). */
export const ArchetypeMatrix: React.FC<{ rows: ArchetypeRow[] }> = ({ rows }) => {
  if (rows.length === 0) return null;
  const models = Array.from(new Set(rows.flatMap(r => r.models.map(m => m.model_id)))).sort();
  return (
    <Section
      flush
      title="By position type"
      description="Blocker pass-all for each model. Most types have only a few positions, so expect wide 95% intervals."
    >
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className={HEAD_ROW}>
              <th className={cx(TH, 'pl-4')}>Position type</th>
              {models.map(m => (
                <th key={m} className={cx(TH, 'text-right last:pr-4')}>{m}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(row => (
              <tr key={row.archetype} className={ROW}>
                <td className={cx(TD, 'pl-4')}>{row.archetype}</td>
                {models.map(m => {
                  const cell = row.models.find(x => x.model_id === m);
                  return (
                    <td key={m} className={cx(TD, 'text-right last:pr-4')}>
                      {cell ? (
                        <Rate value={cell.blocker_pass_all_rate} ci={cell.ci.blocker_pass_all_rate} n={cell.labeled} track />
                      ) : (
                        <NoData why="No responses" />
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
};
