import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client';
import { ArchetypeMatrix } from '../components/analytics/ArchetypeMatrix';
import { ErrorBreakdown } from '../components/analytics/ErrorBreakdown';
import { EvaluatorValidation } from '../components/analytics/EvaluatorValidation';
import { JudgeLab } from '../components/analytics/JudgeLab';
import { MoveSelectionTable } from '../components/analytics/MoveSelectionTable';
import { PassAllLeaderboard } from '../components/analytics/PassAllLeaderboard';
import { AblationPanel, SplitPicker } from '../components/analytics/stats';
import { Button, Card, EmptyState, Notice, PageHeader, buttonClass, cx } from '../components/ui/primitives';
import { useLatest } from '../hooks/useLatest';
import type { SessionAnalytics, SplitKey } from '../types';
import { errorText } from '../utils/errors';
import { humanize, plural, promptModeLabel } from '../utils/labels';

interface Props {
  sessionId: number;
  view: string | undefined;
  onView: (view: string) => void;
  onOpenReview: () => void;
}

const VIEWS = [
  { id: 'overview', label: 'Overview' },
  { id: 'failures', label: 'What goes wrong' },
  { id: 'evaluators', label: 'Evaluators and judges' },
  { id: 'comparisons', label: 'Prompts, boards, position types' },
] as const;

export const AnalyticsDashboardPage: React.FC<Props> = ({ sessionId, view, onView, onOpenReview }) => {
  const [data, setData] = useState<SessionAnalytics | null>(null);
  const [error, setError] = useState('');
  const [split, setSplit] = useState<SplitKey>('all');
  const latest = useLatest(sessionId);

  const load = useCallback(() => {
    setError('');
    latest(api.getSessionAnalytics(sessionId), setData).catch(err => setError(errorText(err)));
  }, [sessionId, latest]);
  useEffect(load, [load]);

  if (error) {
    return (
      <Notice tone="fail" title="Could not load the results" action={<Button variant="secondary" onClick={load}>Try again</Button>}>
        {error}
      </Notice>
    );
  }
  if (!data) return <p className="py-10 text-center text-muted">Loading results…</p>;

  const active = VIEWS.find(v => v.id === view)?.id ?? 'overview';
  const hidden = data.identities_hidden;
  const ungraded = data.total_traces - data.labeled_traces;
  const reviewButton = <Button onClick={onOpenReview}>{hidden && ungraded === 0 ? 'Finalize on Review' : 'Continue grading'}</Button>;
  const hiddenCard = (
    <Card>
      <EmptyState title="Hidden while the session is blind" action={reviewButton}>
        Numbers per model would tell you which response came from where. Finalize the session on Review to see them.
      </EmptyState>
    </Card>
  );
  // Sections stay mounted while hidden, so a running judge and unsaved judge settings survive a switch.
  const section = (id: (typeof VIEWS)[number]['id'], children: React.ReactNode) => (
    <div hidden={active !== id} className="space-y-4">
      {children}
    </div>
  );

  return (
    <div className="space-y-4">
      <PageHeader
        title="Results"
        actions={
          !hidden && (
            <>
              <a href={`/api/export/session/${sessionId}/narrative.md`} download={`error_analysis_report_${sessionId}.md`} className={buttonClass('secondary')}>
                Export report (.md)
              </a>
              <a href={`/api/export/session/${sessionId}/csv`} download={`eval_traces_${sessionId}.csv`} className={buttonClass('ghost')}>
                CSV
              </a>
              <a href={`/api/export/session/${sessionId}/json`} download={`eval_bundle_${sessionId}.json`} className={buttonClass('ghost')}>
                JSON
              </a>
            </>
          )
        }
      >
        {data.labeled_traces} of {plural(data.total_traces, 'response')} graded
        {data.non_model_issue_count > 0 && `, ${data.non_model_issue_count} marked as not the model’s fault`}.
        {hidden && ' Exports unlock when the session is finalized.'}
      </PageHeader>

      {!hidden && ungraded > 0 && (
        <Notice tone="warn" action={reviewButton}>
          {data.labeled_traces === 0
            ? 'Nothing is graded yet, so only the automatic numbers are filled in.'
            : `${plural(ungraded, 'response')} not graded yet. Rates based on your verdicts cover the graded ones only.`}
        </Notice>
      )}

      <nav aria-label="Result sections" className="flex gap-1 overflow-x-auto border-b border-line">
        {VIEWS.map(v => (
          <button
            key={v.id}
            type="button"
            aria-current={active === v.id ? 'true' : undefined}
            onClick={() => onView(v.id)}
            className={cx(
              'px-3 py-2 text-sm font-medium whitespace-nowrap border-b-2 -mb-px -outline-offset-2',
              active === v.id ? 'border-accent-ink text-ink' : 'border-transparent text-muted hover:text-ink'
            )}
          >
            {v.label}
          </button>
        ))}
      </nav>

      {section(
        'overview',
        hidden ? (
          hiddenCard
        ) : (
          <>
            <PassAllLeaderboard rows={data.leaderboard} />
            <MoveSelectionTable leaderboard={data.leaderboard} />
          </>
        )
      )}
      {section('failures', <ErrorBreakdown failurePareto={data.failure_pareto} codeChecks={data.code_check_breakdown} />)}
      {section(
        'evaluators',
        <>
          <div className="flex flex-wrap items-center gap-3">
            <SplitPicker split={split} onSplit={setSplit} />
            <span className="text-muted">Dataset split used for all agreement numbers below</span>
          </div>
          <EvaluatorValidation matrix={data.evaluator_validation[split]} />
          <JudgeLab sessionId={sessionId} gradedCount={data.labeled_traces} failurePareto={data.failure_pareto} split={split} />
        </>
      )}
      {section(
        'comparisons',
        hidden ? (
          hiddenCard
        ) : (
          <>
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
              <AblationPanel
                title="What the model sees"
                description="Position only, or with the engine’s equities."
                rows={data.prompt_mode_ablation}
                name={r => promptModeLabel(r.prompt_mode)}
              />
              <AblationPanel
                title="Board format"
                description="How the position is written in the prompt."
                rows={data.representation_ablation}
                name={r => humanize(r.board_rep)}
              />
            </div>
            {data.prompt_version_ablation.length > 1 && (
              <AblationPanel
                title="Prompt version"
                description="All runs of each version together."
                rows={data.prompt_version_ablation}
                name={r => r.prompt_label}
              />
            )}
            <ArchetypeMatrix rows={data.archetype_matrix} />
          </>
        )
      )}
    </div>
  );
};
