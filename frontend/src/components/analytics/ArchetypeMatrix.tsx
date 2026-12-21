import React from 'react';
import type { ArchetypeRow } from '../../types';
import { CARD, cx } from '../ui/primitives';
import { Rate } from './stats';

/** Blocker Pass-All % per archetype tag and model, with intervals (few positions per tag => wide). */
export const ArchetypeMatrix: React.FC<{ rows: ArchetypeRow[] }> = ({ rows }) => {
  if (rows.length === 0) return null;
  const models = Array.from(new Set(rows.flatMap(r => r.models.map(m => m.model_id)))).sort();
  return (
    <div className={cx(CARD, 'overflow-hidden')}>
      <div className="px-4 py-2.5 border-b border-slate-800 flex justify-between items-center">
        <h3 className="text-sm font-semibold">Archetype × Model (Blocker Pass-All %)</h3>
        <span className="text-slate-400">95% intervals — few positions per archetype means wide intervals</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="bg-slate-950/70 border-b border-slate-800 text-slate-400">
              <th className="py-2 px-3">Archetype</th>
              {models.map(m => (
                <th key={m} className="py-2 px-2 text-right font-mono">{m}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(row => (
              <tr key={row.archetype} className="border-b border-slate-800/70">
                <td className="py-2 px-3">{row.archetype}</td>
                {models.map(m => {
                  const cell = row.models.find(x => x.model_id === m);
                  return (
                    <td key={m} className="py-2 px-2 text-right font-mono">
                      {cell && cell.labeled > 0 ? (
                        <Rate value={cell.blocker_pass_all_rate} ci={cell.ci.blocker_pass_all_rate} />
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
