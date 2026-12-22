import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../../api/client';
import { useLatest } from '../../hooks/useLatest';
import type { AppMeta, DatasetSplit, FailureParetoRow, JudgeRun, SplitKey } from '../../types';
import { errorText } from '../../utils/errors';
import { ProviderOptions } from '../ui/ProviderOptions';
import { CARD, FIELD, cx } from '../ui/primitives';
import { DisagreementList, TnrTile, TprTile } from './stats';

/** Run binary LLM judges on a session and validate them against the human labels. */
export const JudgeLab: React.FC<{ sessionId: number; failurePareto: FailureParetoRow[]; split: SplitKey }> = ({
  sessionId,
  failurePareto,
  split,
}) => {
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
    loadJudgeRuns(sessionId).catch(() => {});
  }, [sessionId, loadJudgeRuns]);

  useEffect(() => {
    const fmId = judgeFailureModeId === 'overall' ? null : Number(judgeFailureModeId);
    latestPrompt(api.getDefaultJudgePrompt(fmId), r => setJudgePrompt(r.prompt_template)).catch(() => {});
  }, [judgeFailureModeId, latestPrompt]);

  const handleRunJudge = async () => {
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
      setJudgeMsg(`Judge error: ${errorText(err)}`);
    } finally {
      setRunningJudge(false);
    }
  };

  const activeJudge = judgeRuns.find(r => r.id === activeJudgeId) || judgeRuns[0] || null;
  const judgeVal = activeJudge?.validation[split];
  const combinedVal = activeJudge?.combined_validation[split];

  return (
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
                {failurePareto.map(fm => (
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
            <span className="font-mono uppercase text-sky-300">Viewing split: {split}</span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <TprTile label="Judge TPR (Failure Recall)" m={judgeVal} valueClass="text-violet-400" />
            <TnrTile label="Judge TNR (Pass Specificity)" m={judgeVal} valueClass="text-emerald-400" />
            <TprTile label="Combined (Code + Judge) TPR" m={combinedVal} valueClass="text-sky-400" />
            <TnrTile label="Combined (Code + Judge) TNR" m={combinedVal} valueClass="text-emerald-300" />
          </div>

          <DisagreementList
            title="Judge vs. Human Disagreements"
            rows={judgeVal.disagreements}
            verdicts={d => `Human: ${d.human_verdict.toUpperCase()} | Judge: ${d.judge_verdict.toUpperCase()}`}
            details={d => (
              <>
                <div className="text-slate-300">Judge: {d.judge_reasoning}</div>
                {d.open_coding_note && <div className="text-slate-500">Human note: {d.open_coding_note}</div>}
              </>
            )}
          />
        </div>
      )}
    </div>
  );
};
