import React, { useEffect, useState } from 'react';
import { api } from '../../api/client';
import type { AppMeta, ExperimentRunSummary, PromptTemplateData } from '../../types';
import { plural, promptModeLabel } from '../../utils/labels';
import { ProviderOptions } from '../ui/ProviderOptions';
import { Button, Checkbox, Disclosure, FIELD, Field, RemoveButton, Section, SegmentedControl, Select, cx, useConfirm } from '../ui/primitives';
import { useNotify } from '../ui/toast';
import { type CostEstimate, estimateCost } from './runCost';

export interface ModelChoice {
  provider: string;
  model_id: string;
}

type Task = 'explain' | 'choose_move';
type Thinking = 'default' | 'off' | 'on';

const PROMPT_MODES = [
  { id: 'position_only', hint: 'The model sees the board only.' },
  { id: 'engine_grounded', hint: 'The model also sees the engine’s equities.' },
];

const toggled = <T,>(list: T[], value: T, on: boolean) => (on ? [...list, value] : list.filter(x => x !== value));

const costText = ({ usd, unknown }: CostEstimate): string => {
  const known = usd > 0 ? `about $${usd < 0.01 ? usd.toFixed(3) : usd.toFixed(2)}, going by earlier runs` : '';
  const open = unknown.length ? `no earlier run to price ${unknown.join(', ')}` : '';
  return [known, open].filter(Boolean).join('; ');
};

/** Models × prompt modes × board formats × prompt versions, and the button that queues them. */
export const MatrixBuilder: React.FC<{
  benchmarkId: number;
  itemCount: number;
  meta: AppMeta | null;
  /** Earlier runs, for the cost estimate. */
  runs: ExperimentRunSummary[];
  models: ModelChoice[];
  onModels: (models: ModelChoice[]) => void;
  onAddModel: (provider: string, modelId: string) => void;
  onLaunched: () => Promise<void>;
}> = ({ benchmarkId, itemCount, meta, runs, models, onModels, onAddModel, onLaunched }) => {
  const notify = useNotify();
  const { confirm, dialog } = useConfirm();
  const [customProvider, setCustomProvider] = useState('omlx');
  const [customModelId, setCustomModelId] = useState('');
  const [promptModes, setPromptModes] = useState<string[]>(['position_only', 'engine_grounded']);
  const [boardReps, setBoardReps] = useState<string[]>(['structured_points']);
  const [savedPrompts, setSavedPrompts] = useState<PromptTemplateData[]>([]);
  const [selectedPromptIds, setSelectedPromptIds] = useState<number[]>([]);
  const [chosenMaxTokens, setMaxTokens] = useState<number | null>(null);
  const maxTokens = chosenMaxTokens ?? meta?.defaults.model.max_tokens ?? null;
  const [enableThinking, setEnableThinking] = useState<Thinking>('default');
  const [nSamples, setNSamples] = useState<number>(1);
  const [task, setTask] = useState<Task>('explain');
  const [launching, setLaunching] = useState(false);

  // Blind move selection must not see the answer: the backend lists the prompt modes and formats it blocks.
  const allowed = (id: string) => task === 'explain' || !meta?.choose_move_blocked.includes(id);
  const activePromptModes = promptModes.filter(allowed);
  const activeBoardReps = boardReps.filter(allowed);
  const promptCount = Math.max(1, selectedPromptIds.length);
  const runsPerModel = activePromptModes.length * activeBoardReps.length * promptCount;
  const runCount = models.length * runsPerModel;
  const requestsPerModel = runsPerModel * itemCount * nSamples;
  const estimate = estimateCost(models, requestsPerModel, runs);

  const missing =
    models.length === 0
      ? 'Add at least one model.'
      : activePromptModes.length === 0
      ? 'Choose what the model sees.'
      : activeBoardReps.length === 0
      ? 'Choose at least one board format.'
      : itemCount === 0
      ? 'This eval set has no positions yet.'
      : '';

  useEffect(() => {
    api.listPrompts().then(setSavedPrompts).catch(err => notify.error(err, 'Could not load the saved prompts'));
  }, [notify]);

  const handleRun = async () => {
    if (estimate.paidRequests > 0) {
      const ok = await confirm({
        title: 'Send requests to a paid API?',
        body: (
          <>
            {plural(estimate.paidRequests, 'request')} will be billed to your API account: {costText(estimate)}.
          </>
        ),
        action: `Start ${plural(runCount, 'run')}`,
      });
      if (!ok) return;
    }
    setLaunching(true);
    try {
      const thinkingFlag = enableThinking === 'default' ? null : enableThinking === 'on';
      const res = await api.runExperiments({
        benchmark_id: benchmarkId,
        models: models.map(m => ({ ...m, ...(maxTokens ? { max_tokens: maxTokens } : {}), enable_thinking: thinkingFlag })),
        prompt_modes: activePromptModes,
        board_reps: activeBoardReps,
        prompt_template_ids: selectedPromptIds,
        framing_mode: task === 'choose_move' ? 'choose_move' : undefined,
        n_samples: nSamples,
      });
      await onLaunched();
      notify(`${plural(res.runs_created, 'run')} started. Progress shows in the table below.`);
    } catch (err) {
      notify.error(err, 'Could not start the runs');
    } finally {
      setLaunching(false);
    }
  };

  const addCustomModel = () => {
    onAddModel(customProvider, customModelId);
    setCustomModelId('');
  };

  return (
    <Section title="New run" description="Every combination of the choices below becomes one run.">
      <div className="divide-y divide-line [&>*]:py-4 [&>*:first-child]:pt-1 [&>*:last-child]:pb-0">
        <Choice title="Models">
          {models.length > 0 && (
            <ul className="mb-2.5 flex flex-wrap gap-1.5">
              {models.map(m => (
                <li key={`${m.provider}-${m.model_id}`} className="inline-flex items-center gap-1 pl-2.5 pr-1 py-0.5 rounded-lg bg-raised border border-line-strong min-w-0">
                  <span className="text-muted">{m.provider}</span>
                  <span className="font-medium break-all">{m.model_id}</span>
                  <RemoveButton label={`Remove ${m.model_id}`} onClick={() => onModels(models.filter(x => x !== m))} />
                </li>
              ))}
            </ul>
          )}
          <form
            className="flex flex-wrap gap-2"
            onSubmit={e => {
              e.preventDefault();
              addCustomModel();
            }}
          >
            <Select aria-label="Provider" value={customProvider} onChange={e => setCustomProvider(e.target.value)} className="w-auto!">
              <ProviderOptions providers={meta?.providers ?? []} />
            </Select>
            <input
              aria-label="Model ID"
              value={customModelId}
              onChange={e => setCustomModelId(e.target.value)}
              placeholder="Model ID, e.g. mlx-community/Qwen3-32B-4bit"
              className={cx(FIELD, 'flex-1 min-w-52')}
            />
            <Button type="submit" variant="secondary" disabled={!customModelId.trim()}>
              Add model
            </Button>
          </form>
        </Choice>

        <Choice title="Task">
          <SegmentedControl
            label="Task"
            value={task}
            onChange={setTask}
            options={[
              { value: 'explain', label: 'Explain the best play' },
              { value: 'choose_move', label: 'Find the best play' },
            ]}
          />
          <p className="mt-1.5 text-muted">
            {task === 'explain'
              ? 'The prompt names the engine’s best play. You grade the explanation.'
              : 'The model must find the play itself and is scored by equity loss. It never sees engine data.'}
          </p>
        </Choice>

        <Choice title="What the model sees">
          <div className="grid sm:grid-cols-2 gap-x-4 gap-y-2">
            {PROMPT_MODES.map(({ id, hint }) => (
              <Checkbox
                key={id}
                disabled={!allowed(id)}
                checked={allowed(id) && promptModes.includes(id)}
                onChange={e => setPromptModes(toggled(promptModes, id, e.target.checked))}
              >
                {promptModeLabel(id)}
                <span className="block text-muted">{hint}</span>
              </Checkbox>
            ))}
          </div>
        </Choice>

        <Choice title="Board format">
          <div className="grid sm:grid-cols-2 gap-x-4 gap-y-1.5">
            {(meta?.board_reps ?? []).map(rep => (
              <Checkbox
                key={rep.id}
                disabled={!allowed(rep.id)}
                checked={allowed(rep.id) && boardReps.includes(rep.id)}
                onChange={e => setBoardReps(toggled(boardReps, rep.id, e.target.checked))}
              >
                {rep.label}
              </Checkbox>
            ))}
          </div>
        </Choice>

        <Choice title="Prompt version">
          {savedPrompts.length > 0 ? (
            <>
              <div className="flex flex-wrap gap-x-4 gap-y-1.5">
                {savedPrompts.map(p => (
                  <Checkbox
                    key={p.id}
                    title={p.notes || p.label}
                    checked={selectedPromptIds.includes(p.id)}
                    onChange={e => setSelectedPromptIds(toggled(selectedPromptIds, p.id, e.target.checked))}
                  >
                    {p.label}
                  </Checkbox>
                ))}
              </div>
              {selectedPromptIds.length === 0 && <p className="mt-1.5 text-muted">None ticked: the built-in wording is used.</p>}
            </>
          ) : (
            <p className="text-muted">Built-in wording. Save your own on the Prompts page to compare versions.</p>
          )}
        </Choice>

        <Disclosure
          summary={
            <>
              Advanced
              <span className="font-normal text-muted">
                {maxTokens ?? '…'} max tokens, {plural(nSamples, 'sample')} per position
              </span>
            </>
          }
        >
          <div className="grid sm:grid-cols-3 gap-3">
            <Field label="Max tokens" hint="Includes thinking.">
              <Select value={maxTokens ?? ''} onChange={e => setMaxTokens(Number(e.target.value))}>
                {[1024, 2048, 4096, 8192, 16384].map(v => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Thinking" hint="oMLX models only.">
              <Select value={enableThinking} onChange={e => setEnableThinking(e.target.value as Thinking)}>
                <option value="default">Model default</option>
                <option value="off">Off</option>
                <option value="on">On</option>
              </Select>
            </Field>
            <Field label="Samples per position" hint="More samples narrow the 95% intervals.">
              <Select value={nSamples} onChange={e => setNSamples(Number(e.target.value))}>
                {[1, 3, 5, 10].map(v => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
        </Disclosure>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 max-w-[52ch]">
            {missing ? (
              <span className="text-warn-ink">{missing}</span>
            ) : (
              <>
                <div className="font-medium tabular-nums">
                  {plural(runCount, 'run')}, {plural(requestsPerModel * models.length, 'response')} in total
                </div>
                <div className={estimate.paidRequests > 0 ? 'text-warn-ink' : 'text-muted'}>
                  {estimate.paidRequests > 0
                    ? `${plural(estimate.paidRequests, 'request')} to paid APIs: ${costText(estimate)}`
                    : 'Free: runs on this Mac only'}
                </div>
              </>
            )}
          </div>
          <Button disabled={launching || missing !== ''} onClick={handleRun} className="px-4 py-2">
            {launching ? 'Starting…' : `Start ${plural(runCount, 'run')}`}
          </Button>
        </div>
      </div>
      {dialog}
    </Section>
  );
};

const Choice: React.FC<{ title: string; children: React.ReactNode }> = ({ title, children }) => (
  <div role="group" aria-label={title} className="grid sm:grid-cols-[9rem_1fr] gap-x-4 gap-y-2">
    <h3 className="font-medium text-soft sm:pt-1">{title}</h3>
    <div className="min-w-0">{children}</div>
  </div>
);
