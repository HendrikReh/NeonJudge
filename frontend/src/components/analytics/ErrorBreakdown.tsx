import React from 'react';
import type { SessionAnalytics } from '../../types';
import { SeverityDot } from '../review/ResponseCard';
import { Section } from '../ui/primitives';

/** One labelled bar; `share` is its length in percent. */
const BarRow: React.FC<{ label: React.ReactNode; title?: string; value: React.ReactNode; share: number }> = ({ label, title, value, share }) => (
  <li title={title}>
    <div className="flex items-baseline justify-between gap-3">
      <span>{label}</span>
      <span className="tabular-nums whitespace-nowrap">{value}</span>
    </div>
    <div aria-hidden className="mt-1 h-1.5 rounded-full bg-raised">
      <div className="h-full rounded-full bg-accent-hover" style={{ width: `${share}%` }} />
    </div>
  </li>
);

/** How often each failure mode was tagged, next to how often each deterministic check failed. */
export const ErrorBreakdown: React.FC<{
  failurePareto: SessionAnalytics['failure_pareto'];
  codeChecks: SessionAnalytics['code_check_breakdown'];
}> = ({ failurePareto, codeChecks }) => {
  const top = Math.max(1, ...failurePareto.map(fm => fm.count));
  const tagged = failurePareto.filter(fm => fm.count > 0);
  const checks = [...codeChecks].sort((a, b) => a.pass_rate - b.pass_rate);
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
      <Section
        title="Failure modes you tagged"
        description={
          <>
            Most frequent first. <SeverityDot severity="blocker" /> blocker <SeverityDot severity="tolerable" /> tolerable
          </>
        }
      >
        {tagged.length === 0 ? (
          <p className="text-muted">
            {failurePareto.length === 0 ? 'No failure modes defined yet.' : 'No response in this session is tagged with a failure mode yet.'}
          </p>
        ) : (
          <ul className="space-y-3">
            {tagged.map(fm => (
              <BarRow
                key={fm.id}
                title={fm.code}
                label={
                  <>
                    <SeverityDot severity={fm.severity} /> <span className="sr-only">{fm.severity}: </span>
                    {fm.name}
                  </>
                }
                value={<strong className="font-semibold">{fm.count}</strong>}
                share={(100 * fm.count) / top}
              />
            ))}
          </ul>
        )}
      </Section>

      <Section title="Code checks" description="Share of responses that passed each automatic check, weakest first.">
        <ul className="space-y-3">
          {checks.map(chk => (
            <BarRow
              key={chk.id}
              title={chk.id}
              label={chk.name}
              value={
                <>
                  <strong className="font-semibold">{chk.pass_rate}%</strong>{' '}
                  <span className="text-muted">
                    {chk.passed}/{chk.total}
                  </span>
                </>
              }
              share={chk.pass_rate}
            />
          ))}
        </ul>
      </Section>
    </div>
  );
};
