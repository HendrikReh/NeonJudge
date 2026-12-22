import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../../api/client';
import { useLatest } from '../../hooks/useLatest';
import type { AppMeta, DatasetSplit, FailureParetoRow, JudgeRun, SplitKey } from '../../types';
import { plural } from '../../utils/labels';
import { isFreeProvider } from '../runner/runCost';
import { ProviderOptions } from '../ui/ProviderOptions';
import { Button, Checkbox, Disclosure, FIELD, Field, Notice, Section, Select, cx } from '../ui/primitives';
import { useNotify } from '../ui/toast';
import { DisagreementList, TnrTile, TprTile } from './stats';

/** Run binary LLM judges on a session and validate them against the human labels. */
export const JudgeLab: React.FC<{ sessionId: number; gradedCount: number; failurePareto: FailureParetoRow[]; split: SplitKey }> = ({
  sessionId,
  gradedCount,
  failurePareto,
  split,
}) => {
  const notify = useNotify();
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
    api.getMeta().then(setMeta).catch(err => notify.error(err, 'Could not load the judge options'));
  }, [notify]);

  useEffect(() => {
    loadJudgeRuns(sessionId).catch(err => notify.error(err, 'Could not load the judge runs'));
  }, [sessionId, loadJudgeRuns, notify]);

  useEffect(() => {
    const fmId = judgeFailureModeId === 'overall' ? null : Number(judgeFailureModeId);
    latestPrompt(api.getDefaultJudgePrompt(fmId), r => setJudgePrompt(r.prompt_template)).catch(() => {});
  }, [judgeFailureModeId, latestPrompt]);

  const handleRunJudge = async () => {
    setRunningJudge(true);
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
      notify(`${created.name} judged ${plural(created.total_judged, 'response')}.`);
    } catch (err) {
      notify.error(err, 'The judge did not finish');
    } finally {
      setRunningJudge(false);
    }
  };

  const activeJudge = judgeRuns.find(r => r.id === activeJudgeId) || judgeRuns[0] || null;
  const judgeVal = activeJudge?.validation[split];
  const paid = judgeProvider !== '' && !isFreeProvider(judgeProvider);
  const combinedVal = activeJudge?.combined_validation[split];

  const form = (
    <div className="space-y-4">
      <div className="grid sm:grid-cols-2 gap-3">
        <Field label="What to judge">
          <Select value={judgeFailureModeId} onChange={e => setJudgeFailureModeId(e.target.value)}>
            <option value="overall">Overall coaching quality</option>
            {failurePareto.map(fm => (
              <option key={fm.id} value={String(fm.id)}>
                {fm.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Examples from train" hint="Your graded train responses shown to the judge.">
          <Select value={judgeFewShot} onChange={e => setChosenFewShot(Number(e.target.value))}>
            {fewShotOptions.map(n => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Judge provider">
          <Select
            value={judgeProvider}
            onChange={e => {
              setChosenProvider(e.target.value);
              if (e.target.value === 'mock') setChosenModelId('mock-binary-judge');
              else if (e.target.value === defaults?.provider) setChosenModelId(null);
            }}
          >
            <ProviderOptions providers={meta?.providers ?? []} />
          </Select>
        </Field>
        <Field label="Judge model">
          <input value={judgeModelId} onChange={e => setChosenModelId(e.target.value)} className={FIELD} />
        </Field>
      </div>
      <div role="group" aria-label="Splits to judge" className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="text-soft font-medium">Judge responses from</span>
        {(['train', 'dev', 'test'] as const).map(sp => (
          <Checkbox
            key={sp}
            checked={judgeSplits.includes(sp)}
            onChange={e => setJudgeSplits(e.target.checked ? [...judgeSplits, sp] : judgeSplits.filter(x => x !== sp))}
          >
            {sp}
          </Checkbox>
        ))}
      </div>
      <Disclosure summary="Judge prompt">
        <textarea
          aria-label="Judge prompt"
          rows={12}
          value={judgePrompt}
          onChange={e => setJudgePrompt(e.target.value)}
          className={cx(FIELD, 'font-mono leading-relaxed')}
        />
      </Disclosure>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className={paid ? 'text-warn-ink' : 'text-muted'}>
          {gradedCount === 0
            ? 'Grade some responses first. A judge is compared with your verdicts.'
            : `Judges up to ${plural(gradedCount, 'graded response')}${paid ? `, billed to your ${judgeProvider} account` : ', free of charge'}.`}
        </span>
        <Button disabled={runningJudge || judgeSplits.length === 0 || gradedCount === 0} onClick={handleRunJudge}>
          {runningJudge ? 'Judging…' : 'Run judge'}
        </Button>
      </div>
    </div>
  );

  return (
    <Section
      title="LLM judge"
      description="A model that grades pass or fail like you do. Trust it only once it agrees with your verdicts on dev, then confirm on test."
      actions={
        judgeRuns.length > 0 && (
          <Select aria-label="Judge run" value={activeJudge?.id ?? ''} onChange={e => setActiveJudgeId(Number(e.target.value))} className="max-w-80">
            {judgeRuns.map(jr => (
              <option key={jr.id} value={jr.id}>
                #{jr.id} {jr.name} · {jr.total_judged} judged
              </option>
            ))}
          </Select>
        )
      }
    >
      <div className="space-y-4">
        {activeJudge && judgeVal && combinedVal && (
          <>
            <p className="text-soft">
              {activeJudge.judge_model_id} judging{' '}
              <span className="font-medium text-ink">{activeJudge.failure_mode_id === null ? 'overall quality' : activeJudge.failure_mode_name}</span> with{' '}
              {plural(activeJudge.few_shot_count, 'example')}. Cost ${activeJudge.total_cost_usd.toFixed(4)}.
            </p>
            {activeJudge.error_count > 0 && <Notice tone="warn">{plural(activeJudge.error_count, 'response')} could not be judged.</Notice>}
            <dl className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <TprTile label="Judge: failures caught (TPR)" m={judgeVal} />
              <TnrTile label="Judge: passes confirmed (TNR)" m={judgeVal} />
              <TprTile label="With code checks: TPR" m={combinedVal} />
              <TnrTile label="With code checks: TNR" m={combinedVal} />
            </dl>
            <DisagreementList
              matrix={judgeVal}
              evaluator="the judge"
              details={d => (
                <p className="text-soft">
                  <span className="text-muted">Judge:</span> {d.judge_reasoning}
                </p>
              )}
            />
          </>
        )}
        {activeJudge ? (
          <Disclosure summary="Run another judge" className="pt-3 border-t border-line">
            {form}
          </Disclosure>
        ) : (
          form
        )}
      </div>
    </Section>
  );
};
