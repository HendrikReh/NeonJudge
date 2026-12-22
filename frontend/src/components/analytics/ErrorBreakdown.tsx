import React from 'react';
import type { SessionAnalytics } from '../../types';
import { CARD, cx } from '../ui/primitives';

/** Failure-mode counts from Axial Coding next to the pass rate of each deterministic check. */
export const ErrorBreakdown: React.FC<{
  failurePareto: SessionAnalytics['failure_pareto'];
  codeChecks: SessionAnalytics['code_check_breakdown'];
}> = ({ failurePareto, codeChecks }) => (
  <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
    <div className={cx(CARD, 'lg:col-span-6 p-4 space-y-2.5')}>
      <h3 className="text-sm font-semibold">Emergent Failure Mode Pareto (Axial Coding Counts)</h3>
      {failurePareto.length === 0 ? (
        <div className="text-slate-500">No failure modes defined yet.</div>
      ) : (
        failurePareto.map(fm => (
          <div key={fm.id} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 flex items-center justify-between gap-2">
            <div>
              <span className="font-semibold">{fm.name}</span>
              <span className={`ml-2 px-1.5 py-0.5 rounded font-mono ${fm.severity === 'blocker' ? 'bg-rose-950 text-rose-300' : 'bg-amber-950 text-amber-300'}`}>
                {fm.severity}
              </span>
            </div>
            <span className="font-mono font-bold text-sm">{fm.count}</span>
          </div>
        ))
      )}
    </div>

    <div className={cx(CARD, 'lg:col-span-6 p-4 space-y-2.5')}>
      <h3 className="text-sm font-semibold">Deterministic Code-Based Checks Drilldown</h3>
      {codeChecks.map(chk => (
        <div key={chk.id} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 flex items-center justify-between gap-2">
          <div>
            <div className="font-mono font-semibold text-slate-200">{chk.id}</div>
            <div className="text-slate-400">{chk.name}</div>
          </div>
          <div className="text-right font-mono">
            <span className={chk.pass_rate === 100 ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
              {chk.pass_rate}%
            </span>
            <div className="text-slate-500">{chk.passed}/{chk.total}</div>
          </div>
        </div>
      ))}
    </div>
  </div>
);
