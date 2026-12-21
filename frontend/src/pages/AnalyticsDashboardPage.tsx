import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { ArchetypeMatrix } from '../components/analytics/ArchetypeMatrix';
import { ErrorBreakdown } from '../components/analytics/ErrorBreakdown';
import { EvaluatorValidation } from '../components/analytics/EvaluatorValidation';
import { JudgeLab } from '../components/analytics/JudgeLab';
import { MoveSelectionTable } from '../components/analytics/MoveSelectionTable';
import { PassAllLeaderboard } from '../components/analytics/PassAllLeaderboard';
import { AblationPanel } from '../components/analytics/stats';
import { BUTTON_PRIMARY, BUTTON_SECONDARY, CARD, cx } from '../components/ui/primitives';
import { useLatest } from '../hooks/useLatest';
import type { SessionAnalytics, SplitKey } from '../types';

interface Props {
  sessionId: number | null;
}

const HUMAN = { label: 'Human', metric: 'human_pass_rate' } as const;
const CODE = { label: 'Code', metric: 'code_eval_pass_rate' } as const;

export const AnalyticsDashboardPage: React.FC<Props> = ({ sessionId }) => {
  const [data, setData] = useState<SessionAnalytics | null>(null);
  const [split, setSplit] = useState<SplitKey>('all');
  const latest = useLatest(sessionId);

  useEffect(() => {
    if (sessionId) latest(api.getSessionAnalytics(sessionId), setData).catch(() => {});
  }, [sessionId, latest]);

  if (!sessionId || !data) {
    return (
      <div className={cx(CARD, 'p-10 text-center text-xs text-slate-400')}>
        Select or seed a review session to view Pass-All metrics, Failure Mode Pareto, and TPR/TNR validation.
      </div>
    );
  }

  return (
    <div className="space-y-4 text-xs">
      <div className={cx(CARD, 'p-4 flex flex-wrap items-center justify-between gap-3')}>
        <div>
          <h2 className="text-sm font-semibold">5. Pass-All Analytics, TPR / TNR Validation &amp; Narrative Export</h2>
          <p className="text-slate-400">
            Session: <span className="text-slate-200 font-medium">{data.session_name}</span> · Labeled {data.labeled_traces}/{data.total_traces} traces · Non-Model Issues: {data.non_model_issue_count}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {data.identities_hidden ? (
            <span
              className="px-3 py-1.5 rounded-lg bg-slate-800 border border-slate-700 text-slate-400"
              title="Exports contain model identities. Finalize the blind session in Expert Review to export."
            >
              Exports unlock when this blind session is finalized
            </span>
          ) : (
            <>
              <a href={`/api/export/session/${sessionId}/narrative.md`} download={`error_analysis_report_${sessionId}.md`} className={BUTTON_PRIMARY}>
                Export Narrative Report (.md)
              </a>
              <a href={`/api/export/session/${sessionId}/json`} download={`eval_bundle_${sessionId}.json`} className={BUTTON_SECONDARY}>
                JSON Bundle
              </a>
              <a href={`/api/export/session/${sessionId}/csv`} download={`eval_traces_${sessionId}.csv`} className={BUTTON_SECONDARY}>
                CSV Traces
              </a>
            </>
          )}
        </div>
      </div>

      {data.identities_hidden && (
        <div className="bg-amber-950/40 border border-amber-800 text-amber-200 rounded-xl px-4 py-2.5">
          <strong>Blind session in progress.</strong> Per-model leaderboard, ablations and the archetype matrix are hidden,
          and disagreement rows carry no model, so grading stays blind. Code-check TPR/TNR, failure Pareto and judge
          validation are shown model-free. Finalize the session in Expert Review to see everything.
        </div>
      )}

      <PassAllLeaderboard rows={data.leaderboard} />
      <MoveSelectionTable leaderboard={data.leaderboard} />
      <ErrorBreakdown failurePareto={data.failure_pareto} codeChecks={data.code_check_breakdown} />
      <EvaluatorValidation matrix={data.evaluator_validation[split]} split={split} onSplit={setSplit} />
      <JudgeLab sessionId={sessionId} failurePareto={data.failure_pareto} split={split} />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <AblationPanel title="Board Representation Ablation" rows={data.representation_ablation} name={r => r.board_rep} second={CODE} />
        <AblationPanel
          title="Prompt Mode Ablation (Position-Only vs. Engine-Grounded)"
          rows={data.prompt_mode_ablation}
          name={r => r.prompt_mode}
          second={HUMAN}
        />
      </div>
      {data.prompt_version_ablation.length > 1 && (
        <AblationPanel title="Prompt Version Ablation" rows={data.prompt_version_ablation} name={r => r.prompt_label} second={CODE} />
      )}
      <ArchetypeMatrix rows={data.archetype_matrix} />
    </div>
  );
};
