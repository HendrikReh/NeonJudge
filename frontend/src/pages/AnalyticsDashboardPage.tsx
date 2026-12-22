import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client';
import { useLatest } from '../hooks/useLatest';
import type { AppMeta, ArchetypeRow, DatasetSplit, Interval, JudgeRun, LeaderboardRow, MoveSelectionStats, SessionAnalytics, SplitKey } from '../types';
import { ProviderOptions } from '../components/ui/ProviderOptions';
import { BUTTON_PRIMARY, BUTTON_SECONDARY, CARD, FIELD, INSET, cx } from '../components/ui/primitives';

interface Props {
  sessionId: number | null;
}

export const AnalyticsDashboardPage: React.FC<Props> = ({ sessionId }) => {
  const [data, setData] = useState<SessionAnalytics | null>(null);
  const [splitTab, setSplitTab] = useState<SplitKey>('all');

  // LLM-as-Judge Lab state
  const [judgeRuns, setJudgeRuns] = useState<JudgeRun[]>([]);
  const [activeJudgeId, setActiveJudgeId] = useState<number | null>(null);
  const [judgeFailureModeId, setJudgeFailureModeId] = useState<string>('overall');
  // null = not chosen here: the [judge] defaults of backend/neonjudge.toml apply.
  const [meta, setMeta] = useState<AppMeta | null>(null);
  const [chosenProvider, setChosenProvider] = useState<string | null>(null);
  const [chosenModelId, setChosenModelId] = useState<string | null>(null);
  const [chosenFewShot, setChosenFewShot] = useState<number | null>(null);
  const defaults = meta?.defaults.judge_run;
  const judgeProvider = chosenProvider ?? defaults?.provider ?? '';
  const judgeModelId = chosenModelId ?? defaults?.model_id ?? '';
  const judgeFewShot = chosenFewShot ?? defaults?.few_shot_count ?? 0;
  const fewShotOptions = Array.from(new Set([0, 2, 4, 6, judgeFewShot])).sort((a, b) => a - b);
  const [judgeSplits, setJudgeSplits] = useState<DatasetSplit[]>(['train', 'dev', 'test']);
  const [judgePrompt, setJudgePrompt] = useState<string>('');
  const [runningJudge, setRunningJudge] = useState<boolean>(false);
  const [judgeMsg, setJudgeMsg] = useState<string>('');

  const latestAnalytics = useLatest(sessionId);
  const latestJudgeRuns = useLatest(sessionId);
  const latestPrompt = useLatest();

  const loadJudgeRuns = useCallback(
    (sid: number) =>
      latestJudgeRuns(api.listJudgeRuns(sid), runs => {
        setJudgeRuns(runs);
        setActiveJudgeId(prev => (runs.length && !runs.some(r => r.id === prev) ? runs[0].id : prev));
      }),
    [latestJudgeRuns]
  );

  useEffect(() => {
    api.getMeta().then(setMeta).catch(() => {});
  }, []);

  useEffect(() => {
    if (!sessionId) return;
    latestAnalytics(api.getSessionAnalytics(sessionId), setData).catch(() => {});
    loadJudgeRuns(sessionId).catch(() => {});
  }, [sessionId, latestAnalytics, loadJudgeRuns]);

  useEffect(() => {
    const fmId = judgeFailureModeId === 'overall' ? null : Number(judgeFailureModeId);
    latestPrompt(api.getDefaultJudgePrompt(fmId), r => setJudgePrompt(r.prompt_template)).catch(() => {});
  }, [judgeFailureModeId, latestPrompt]);

  const handleRunJudge = async () => {
    if (!sessionId) return;
    setRunningJudge(true);
    setJudgeMsg('Running binary LLM-as-Judge with train-only few-shot calibration...');
    try {
      const created = await api.runLLMJudge({
        session_id: sessionId,
        failure_mode_id: judgeFailureModeId === 'overall' ? null : Number(judgeFailureModeId),
        // Left out when empty: the backend then uses its configured defaults.
        judge_provider: judgeProvider || undefined,
        judge_model_id: judgeModelId.trim() || undefined,
        prompt_template: judgePrompt.trim() || undefined,
        few_shot_count: chosenFewShot ?? defaults?.few_shot_count,
        target_splits: judgeSplits,
        labeled_only: true,
        enable_thinking: false,
      });
      await loadJudgeRuns(sessionId);
      setActiveJudgeId(created.id);
      setJudgeMsg(`Completed "${created.name}" — judged ${created.total_judged} trace(s) using ${created.few_shot_count} train-split few-shot example(s).`);
    } catch (err) {
      setJudgeMsg(`Judge error: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setRunningJudge(false);
    }
  };

  if (!sessionId || !data) {
    return (
      <div className={cx(CARD, 'p-10 text-center text-xs text-slate-400')}>
        Select or seed a review session to view Pass-All metrics, Failure Mode Pareto, and TPR/TNR validation.
      </div>
    );
  }

  const val = data.evaluator_validation[splitTab];
  const moveSelectionRows = data.leaderboard.filter(hasMoveSelection);
  const activeJudge = judgeRuns.find(r => r.id === activeJudgeId) || judgeRuns[0] || null;
  const judgeVal = activeJudge ? activeJudge.validation[splitTab] : null;
  const combinedVal = activeJudge ? activeJudge.combined_validation[splitTab] : null;

  return (
    <div className="space-y-4 text-xs">
      {/* Header + Hamel Narrative / Portable Exports */}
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

      {/* 1. Pass-All Leaderboard */}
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
              {data.leaderboard.map((row, i) => (
                <tr key={i} className="border-b border-slate-800/70">
                  <td className="py-2.5 px-3">
                    <div className="font-mono font-semibold text-slate-100">{row.model_id}</div>
                    <div className="text-slate-400">
                      {row.provider} · {row.labeled}/{row.total} labeled
                      {row.samples_per_item > 1 && ` · ${row.items} pos × ${row.samples_per_item} samples`}
                    </div>
                  </td>
                  <td className="py-2.5 px-2 font-mono text-slate-300">
                    <div>{row.prompt_mode}</div>
                    <div className="text-slate-500">{row.board_rep}</div>
                    {row.prompt_label && row.prompt_label !== 'built-in' && <div className="text-violet-300">prompt {row.prompt_label}</div>}
                    {row.framing_mode === 'choose_move' && <div className="text-amber-300">find the move (blind)</div>}
                  </td>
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
      {/* 1b. Blind Move Selection (choose_move runs) */}
      {moveSelectionRows.length > 0 && <MoveSelectionTable rows={moveSelectionRows} />}

      {/* 2. Failure Mode Pareto & Code-Eval Drilldown */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-6 bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2.5">
          <h3 className="text-sm font-semibold">Emergent Failure Mode Pareto (Axial Coding Counts)</h3>
          {data.failure_pareto.length === 0 ? (
            <div className="text-slate-500">No failure modes defined yet.</div>
          ) : (
            data.failure_pareto.map(fm => (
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

        <div className="lg:col-span-6 bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2.5">
          <h3 className="text-sm font-semibold">Deterministic Code-Based Checks Drilldown</h3>
          {data.code_check_breakdown.map(chk => (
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

      {/* 3. Hamel Evaluator Validation: TPR / TNR by Train/Dev/Test Split */}
      <div className={cx(CARD, 'p-4 space-y-3')}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold">Automated Evaluator Validation — TPR &amp; TNR vs. Human Labels</h3>
            <p className="text-slate-400">
              Positive = Error present (Human FAIL). High <strong className="text-slate-200">TPR</strong> catches failures; high <strong className="text-slate-200">TNR</strong> avoids false alarms.
            </p>
          </div>
          <div className="inline-flex rounded-lg border border-slate-700 bg-slate-950 p-0.5">
            {(['all', 'train', 'dev', 'test'] as const).map(sp => (
              <button
                key={sp}
                onClick={() => setSplitTab(sp)}
                className={`px-2.5 py-1 rounded-md font-mono uppercase ${
                  splitTab === sp ? 'bg-sky-600 text-white' : 'text-slate-400'
                }`}
              >
                {sp}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className={INSET}>
            <div className="text-slate-400">TPR (Failure Recall)</div>
            <div className="text-lg font-mono font-bold text-sky-400">{val.tpr !== null ? `${val.tpr}%` : 'N/A'}</div>
            <div className="text-slate-500 font-mono">TP={val.tp} / FN={val.fn}</div>
          </div>
          <div className={INSET}>
            <div className="text-slate-400">TNR (Pass Specificity)</div>
            <div className="text-lg font-mono font-bold text-emerald-400">{val.tnr !== null ? `${val.tnr}%` : 'N/A'}</div>
            <div className="text-slate-500 font-mono">TN={val.tn} / FP={val.fp}</div>
          </div>
          <div className={INSET}>
            <div className="text-slate-400">False Negatives (Missed by Code)</div>
            <div className="text-lg font-mono font-bold text-amber-400">{val.fn}</div>
            <div className="text-slate-500">Candidates for LLM-as-Judge</div>
          </div>
          <div className={INSET}>
            <div className="text-slate-400">False Positives (False Alarms)</div>
            <div className="text-lg font-mono font-bold text-rose-400">{val.fp}</div>
            <div className="text-slate-500">Tighten code-check rules</div>
          </div>
        </div>

        {val.disagreements.length > 0 && (
          <div className="space-y-1.5 pt-2 border-t border-slate-800">
            <div className="font-semibold text-slate-300">Disagreement Traces ({val.disagreements.length})</div>
            {val.disagreements.map((d, idx) => (
              <div key={idx} className="p-2 rounded bg-slate-950 border border-slate-800 flex flex-wrap justify-between gap-2">
                <span>
                  <span className={`px-1.5 py-0.5 rounded font-mono font-bold mr-2 ${d.type === 'FN' ? 'bg-amber-950 text-amber-300' : 'bg-rose-950 text-rose-300'}`}>
                    {d.type}
                  </span>
                  <span className="font-mono">{d.model_id}</span> [{d.dataset_split}] — {d.open_coding_note || '(No note)'}
                </span>
                <span className="font-mono text-slate-400">Human: {d.human_verdict} | Code: {d.code_eval_passed ? 'PASS' : 'FAIL'}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 3b. Binary LLM-as-Judge Lab & TPR / TNR Validation */}
      <div className={cx(CARD, 'p-4 space-y-3')}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold">Binary LLM-as-Judge Lab — TPR &amp; TNR Validation (Train-Only Few-Shot)</h3>
            <p className="text-slate-400">
              Build binary PASS/FAIL judges for high-impact emergent failure modes. Few-shot examples are drawn strictly from <span className="font-mono text-slate-200">train</span> to keep <span className="font-mono text-slate-200">dev/test</span> leak-free.
            </p>
          </div>
          {judgeRuns.length > 0 && (
            <select
              value={activeJudge?.id ?? ''}
              onChange={e => setActiveJudgeId(Number(e.target.value))}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono max-w-[320px]"
            >
              {judgeRuns.map(jr => (
                <option key={jr.id} value={jr.id}>
                  #{jr.id} {jr.name} ({jr.total_judged} judged)
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 p-3 rounded-lg bg-slate-950/70 border border-slate-800">
          <div className="lg:col-span-5 space-y-2">
            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1">
                <span className="text-slate-400">Target Failure Mode</span>
                <select
                  value={judgeFailureModeId}
                  onChange={e => setJudgeFailureModeId(e.target.value)}
                  className={FIELD}
                >
                  <option value="overall">Overall Coaching Quality</option>
                  {data.failure_pareto.map(fm => (
                    <option key={fm.id} value={String(fm.id)}>
                      {fm.code} ({fm.severity})
                    </option>
                  ))}
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-slate-400">Judge Provider</span>
                <select
                  value={judgeProvider}
                  onChange={e => {
                    setChosenProvider(e.target.value);
                    if (e.target.value === 'mock') setChosenModelId('mock-binary-judge');
                    else if (e.target.value === defaults?.provider) setChosenModelId(null);
                  }}
                  className={FIELD}
                >
                  <ProviderOptions providers={meta?.providers ?? []} />
                </select>
              </label>
            </div>

            <div className="grid grid-cols-3 gap-2">
              <label className="col-span-2 space-y-1">
                <span className="text-slate-400">Judge Model ID</span>
                <input
                  value={judgeModelId}
                  onChange={e => setChosenModelId(e.target.value)}
                  className={cx(FIELD, 'font-mono')}
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-400">Train Few-Shot</span>
                <select
                  value={judgeFewShot}
                  onChange={e => setChosenFewShot(Number(e.target.value))}
                  className={cx(FIELD, 'font-mono')}
                >
                  {fewShotOptions.map(n => (
                    <option key={n} value={n}>{n}</option>
                  ))}
                </select>
              </label>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <div className="flex items-center gap-3">
                <span className="text-slate-400">Splits:</span>
                {(['train', 'dev', 'test'] as const).map(sp => (
                  <label key={sp} className="inline-flex items-center gap-1 cursor-pointer font-mono">
                    <input
                      type="checkbox"
                      checked={judgeSplits.includes(sp)}
                      onChange={e =>
                        setJudgeSplits(e.target.checked ? [...judgeSplits, sp] : judgeSplits.filter(x => x !== sp))
                      }
                      className="accent-violet-500"
                    />
                    {sp}
                  </label>
                ))}
              </div>
              <button
                disabled={runningJudge || judgeSplits.length === 0}
                onClick={handleRunJudge}
                className="px-3.5 py-1.5 rounded-lg bg-violet-600 hover:bg-violet-500 disabled:opacity-45 text-white font-semibold"
              >
                {runningJudge ? 'Judging...' : 'Run Binary Judge'}
              </button>
            </div>
          </div>

          <div className="lg:col-span-7 space-y-1">
            <label className="text-slate-400">Binary Judge Rubric Prompt (strict PASS / FAIL JSON)</label>
            <textarea
              rows={6}
              value={judgePrompt}
              onChange={e => setJudgePrompt(e.target.value)}
              className={cx(FIELD, 'font-mono text-[11px] leading-relaxed')}
            />
          </div>
        </div>

        {judgeMsg && (
          <div className="px-3 py-2 rounded-lg border border-violet-800 bg-violet-950/40 text-violet-200">{judgeMsg}</div>
        )}

        {activeJudge && judgeVal && combinedVal && (
          <div className="space-y-3 pt-1">
            <div className="flex flex-wrap items-center justify-between gap-2 text-slate-400">
              <span>
                Active Run: <strong className="text-slate-200">{activeJudge.name}</strong> · Criterion:{' '}
                <span className="font-mono text-violet-300">{activeJudge.failure_mode_code}</span> · Few-shot (train):{' '}
                <span className="font-mono">{activeJudge.few_shot_count}</span> · Cost:{' '}
                <span className="font-mono">${activeJudge.total_cost_usd.toFixed(4)}</span>
              </span>
              <span className="font-mono uppercase text-sky-300">Viewing split: {splitTab}</span>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className={INSET}>
                <div className="text-slate-400">Judge TPR (Failure Recall)</div>
                <div className="text-lg font-mono font-bold text-violet-400">
                  {judgeVal.tpr !== null ? `${judgeVal.tpr}%` : 'N/A'}
                </div>
                <div className="text-slate-500 font-mono">TP={judgeVal.tp} / FN={judgeVal.fn}</div>
              </div>
              <div className={INSET}>
                <div className="text-slate-400">Judge TNR (Pass Specificity)</div>
                <div className="text-lg font-mono font-bold text-emerald-400">
                  {judgeVal.tnr !== null ? `${judgeVal.tnr}%` : 'N/A'}
                </div>
                <div className="text-slate-500 font-mono">TN={judgeVal.tn} / FP={judgeVal.fp}</div>
              </div>
              <div className={INSET}>
                <div className="text-slate-400">Combined (Code + Judge) TPR</div>
                <div className="text-lg font-mono font-bold text-sky-400">
                  {combinedVal.tpr !== null ? `${combinedVal.tpr}%` : 'N/A'}
                </div>
                <div className="text-slate-500 font-mono">TP={combinedVal.tp} / FN={combinedVal.fn}</div>
              </div>
              <div className={INSET}>
                <div className="text-slate-400">Combined (Code + Judge) TNR</div>
                <div className="text-lg font-mono font-bold text-emerald-300">
                  {combinedVal.tnr !== null ? `${combinedVal.tnr}%` : 'N/A'}
                </div>
                <div className="text-slate-500 font-mono">TN={combinedVal.tn} / FP={combinedVal.fp}</div>
              </div>
            </div>

            {judgeVal.disagreements.length > 0 && (
              <div className="space-y-1.5 pt-2 border-t border-slate-800">
                <div className="font-semibold text-slate-300">Judge vs. Human Disagreements ({judgeVal.disagreements.length})</div>
                {judgeVal.disagreements.map((d, idx) => (
                  <div key={idx} className="p-2.5 rounded bg-slate-950 border border-slate-800 space-y-1">
                    <div className="flex flex-wrap justify-between gap-2">
                      <span>
                        <span className={`px-1.5 py-0.5 rounded font-mono font-bold mr-2 ${d.type === 'FN' ? 'bg-amber-950 text-amber-300' : 'bg-rose-950 text-rose-300'}`}>
                          {d.type}
                        </span>
                        <span className="font-mono">{d.model_id}</span> [{d.dataset_split}]
                      </span>
                      <span className="font-mono text-slate-400">
                        Human: {d.human_verdict.toUpperCase()} | Judge: {String(d.judge_verdict).toUpperCase()}
                      </span>
                    </div>
                    <div className="text-slate-300">Judge: {d.judge_reasoning}</div>
                    {d.open_coding_note && <div className="text-slate-500">Human note: {d.open_coding_note}</div>}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* 4. Board Representation & Prompt Mode Ablations */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className={cx(CARD, 'p-4 space-y-2')}>
          <h3 className="text-sm font-semibold">Board Representation Ablation</h3>
          {data.representation_ablation.map(r => (
            <div key={r.board_rep} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 flex justify-between gap-3 font-mono">
              <span className="shrink-0">{r.board_rep}</span>
              <span className="text-right">
                Blocker Pass-All: <strong className="text-emerald-400">{r.blocker_pass_all_rate}%</strong> <CI ci={r.ci.blocker_pass_all_rate} /> · Code:{' '}
                {r.code_eval_pass_rate}% <CI ci={r.ci.code_eval_pass_rate} />
              </span>
            </div>
          ))}
        </div>
        <div className={cx(CARD, 'p-4 space-y-2')}>
          <h3 className="text-sm font-semibold">Prompt Mode Ablation (Position-Only vs. Engine-Grounded)</h3>
          {data.prompt_mode_ablation.map(p => (
            <div key={p.prompt_mode} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 flex justify-between gap-3 font-mono">
              <span className="shrink-0">{p.prompt_mode}</span>
              <span className="text-right">
                Blocker Pass-All: <strong className="text-emerald-400">{p.blocker_pass_all_rate}%</strong> <CI ci={p.ci.blocker_pass_all_rate} /> · Human:{' '}
                {p.human_pass_rate}% <CI ci={p.ci.human_pass_rate} />
              </span>
            </div>
          ))}
        </div>
      </div>

      {data.prompt_version_ablation.length > 1 && (
        <div className={cx(CARD, 'p-4 space-y-2')}>
          <h3 className="text-sm font-semibold">Prompt Version Ablation</h3>
          {data.prompt_version_ablation.map(p => (
            <div key={p.prompt_label} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 flex justify-between gap-3 font-mono">
              <span className="shrink-0">{p.prompt_label}</span>
              <span className="text-right">
                Blocker Pass-All: <strong className="text-emerald-400">{p.blocker_pass_all_rate}%</strong> <CI ci={p.ci.blocker_pass_all_rate} /> · Code:{' '}
                {p.code_eval_pass_rate}% <CI ci={p.ci.code_eval_pass_rate} />
              </span>
            </div>
          ))}
        </div>
      )}

      {/* 5. Archetype x Model Matrix */}
      {data.archetype_matrix.length > 0 && <ArchetypeMatrix rows={data.archetype_matrix} />}
    </div>
  );
};

type MoveSelectionRow = LeaderboardRow & { move_selection: MoveSelectionStats };
const hasMoveSelection = (row: LeaderboardRow): row is MoveSelectionRow => row.move_selection !== null;

/** A 95% confidence interval in muted text, e.g. "[41–80]". */
const CI: React.FC<{ ci: Interval }> = ({ ci }) =>
  ci ? (
    <span className="text-slate-500 font-normal" title="95% confidence interval">
      [{ci[0]}–{ci[1]}]
    </span>
  ) : null;

/** A pass rate with its 95% interval underneath. */
const Rate: React.FC<{ value: number; ci: Interval; strong?: boolean }> = ({ value, ci, strong }) => (
  <>
    <div className={strong ? 'font-bold text-emerald-400' : undefined}>{value}%</div>
    <div className="text-[11px]">
      <CI ci={ci} />
    </div>
  </>
);

/** Blind move selection per configuration: did the model find the engine's play, and how much did it give up? */
const MoveSelectionTable: React.FC<{ rows: MoveSelectionRow[] }> = ({ rows }) => (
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
                <td className="py-2.5 px-2 font-mono text-slate-300">
                  <div>{row.prompt_mode}</div>
                  <div className="text-slate-500">{row.board_rep}</div>
                  {row.prompt_label && row.prompt_label !== 'built-in' && <div className="text-violet-300">prompt {row.prompt_label}</div>}
                </td>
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

/** Blocker Pass-All % per archetype tag and model, with intervals (few positions per tag => wide). */
const ArchetypeMatrix: React.FC<{ rows: ArchetypeRow[] }> = ({ rows }) => {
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
