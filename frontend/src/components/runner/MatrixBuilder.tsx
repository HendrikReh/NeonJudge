import React, { useEffect, useState } from 'react';
import { api } from '../../api/client';
import type { AppMeta, PromptTemplateData } from '../../types';
import { errorText } from '../../utils/errors';
import { ProviderOptions } from '../ui/ProviderOptions';
import { BUTTON_SECONDARY, CARD, SegmentedControl, cx } from '../ui/primitives';

export interface ModelChoice {
  provider: string;
  model_id: string;
}

type Task = 'explain' | 'choose_move';

/** Models × prompt modes × board formats × prompt versions, and the button that queues them. */
export const MatrixBuilder: React.FC<{
  benchmarkId: number | null;
  meta: AppMeta | null;
  models: ModelChoice[];
  onModels: (models: ModelChoice[]) => void;
  onAddModel: (provider: string, modelId: string) => void;
  onLaunched: () => Promise<void>;
  onMessage: (msg: string) => void;
}> = ({ benchmarkId, meta, models, onModels, onAddModel, onLaunched, onMessage }) => {
  const [customProvider, setCustomProvider] = useState('omlx');
  const [customModelId, setCustomModelId] = useState('');
  const [promptModes, setPromptModes] = useState<string[]>(['position_only', 'engine_grounded']);
  const [boardReps, setBoardReps] = useState<string[]>(['structured_points']);
  const [savedPrompts, setSavedPrompts] = useState<PromptTemplateData[]>([]);
  const [selectedPromptIds, setSelectedPromptIds] = useState<number[]>([]);
  const [chosenMaxTokens, setMaxTokens] = useState<number | null>(null);
  const maxTokens = chosenMaxTokens ?? meta?.defaults.model.max_tokens ?? null;
  const [enableThinking, setEnableThinking] = useState<'default' | 'off' | 'on'>('default');
  const [nSamples, setNSamples] = useState<number>(1);
  const [task, setTask] = useState<Task>('explain');
  // Blind move selection must not see the answer: the backend lists the prompt modes and formats it blocks.
  const allowed = (id: string) => task === 'explain' || !meta?.choose_move_blocked.includes(id);
  const activePromptModes = promptModes.filter(allowed);
  const activeBoardReps = boardReps.filter(allowed);
  const promptMultiplier = Math.max(1, selectedPromptIds.length);
  const matrixSize = models.length * activePromptModes.length * activeBoardReps.length * promptMultiplier;
  const [launching, setLaunching] = useState(false);

  useEffect(() => {
    api.listPrompts().then(setSavedPrompts).catch(() => {});
  }, []);

  const handleRunMatrix = async () => {
    if (!benchmarkId) {
      onMessage('Select an Eval Set first.');
      return;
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
      onMessage(`Queued ${res.runs_created} experiment run(s). They run in the background; every response passes the deterministic code checks.`);
    } catch (err) {
      onMessage(`Run error: ${errorText(err)}`);
    } finally {
      setLaunching(false);
    }
  };

  return (
    <div className={cx(CARD, 'p-4 space-y-3')}>
      <h3 className="text-sm font-semibold">Configure Experiment Matrix</h3>
      <div>
        <div className="text-slate-400 mb-1.5">Models in Run ({models.length})</div>
        <div className="flex flex-wrap gap-1.5 mb-2">
          {models.map(m => (
            <span key={`${m.provider}-${m.model_id}`} className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-800 border border-slate-700 font-mono">
              <span className="text-sky-400">{m.provider}:</span>{m.model_id}
              <button onClick={() => onModels(models.filter(x => x !== m))} className="text-slate-400 hover:text-rose-400">✕</button>
            </span>
          ))}
        </div>
        <div className="flex flex-wrap gap-2">
          <select value={customProvider} onChange={e => setCustomProvider(e.target.value)} className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5">
            <ProviderOptions providers={meta?.providers ?? []} />
          </select>
          <input value={customModelId} onChange={e => setCustomModelId(e.target.value)} placeholder="e.g. mlx-community/Qwen3-32B-4bit or claude-opus-5-5" className="flex-1 min-w-[200px] rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono" />
          <button onClick={() => { onAddModel(customProvider, customModelId); setCustomModelId(''); }} className={BUTTON_SECONDARY}>
            + Add Model
          </button>
        </div>
      </div>

      <div className="pt-2 border-t border-slate-800 flex flex-wrap items-center gap-3">
        <span className="text-slate-400">Task:</span>
        <SegmentedControl
          size="sm"
          value={task}
          onChange={setTask}
          options={[
            { value: 'explain', label: "Explain the engine's play" },
            { value: 'choose_move', label: 'Find the move (blind)' },
          ]}
        />
        <span className="text-slate-500">
          {task === 'explain'
            ? 'The prompt names the best play; humans grade the explanation.'
            : 'The model must find the play itself; scored by engine equity loss. Position-only prompts.'}
        </span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-slate-800">
        <div>
          <div className="text-slate-400 mb-1.5">Prompt Modes</div>
          {['position_only', 'engine_grounded'].map(pm => (
            <label key={pm} className={`flex items-center gap-2 py-0.5 cursor-pointer ${allowed(pm) ? '' : 'opacity-40'}`}>
              <input
                type="checkbox"
                disabled={!allowed(pm)}
                checked={allowed(pm) && promptModes.includes(pm)}
                onChange={e => setPromptModes(e.target.checked ? [...promptModes, pm] : promptModes.filter(x => x !== pm))}
                className="accent-sky-500"
              />
              <span className="font-mono">{pm}</span>
            </label>
          ))}
        </div>
        <div>
          <div className="text-slate-400 mb-1.5">Board Representation Axis</div>
          {(meta?.board_reps ?? []).map(rep => (
            <label key={rep.id} className={`flex items-center gap-2 py-0.5 cursor-pointer ${allowed(rep.id) ? '' : 'opacity-40'}`}>
              <input
                type="checkbox"
                disabled={!allowed(rep.id)}
                checked={allowed(rep.id) && boardReps.includes(rep.id)}
                onChange={e => setBoardReps(e.target.checked ? [...boardReps, rep.id] : boardReps.filter(x => x !== rep.id))}
                className="accent-sky-500"
              />
              <span>{rep.label}</span>
            </label>
          ))}
        </div>
      </div>

      <div className="pt-2 border-t border-slate-800 space-y-1.5">
        <div className="flex items-center justify-between gap-2">
          <span className="text-slate-400">
            Prompt Versions ({selectedPromptIds.length ? `${selectedPromptIds.length} selected` : 'built-in default'})
          </span>
          {selectedPromptIds.length > 0 && (
            <button
              onClick={() => setSelectedPromptIds([])}
              className="text-[11px] text-slate-400 hover:text-slate-200"
            >
              Clear (use built-in)
            </button>
          )}
        </div>
        {savedPrompts.length > 0 ? (
          <div className="flex flex-wrap gap-2">
            {savedPrompts.map(p => {
              const checked = selectedPromptIds.includes(p.id);
              return (
                <label
                  key={p.id}
                  title={p.notes || p.label}
                  className={cx(
                    'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border cursor-pointer font-mono transition',
                    checked
                      ? 'border-violet-500 bg-violet-950/40 text-violet-200'
                      : 'border-slate-800 bg-slate-950 text-slate-300 hover:border-slate-700'
                  )}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={e =>
                      setSelectedPromptIds(
                        e.target.checked
                          ? [...selectedPromptIds, p.id]
                          : selectedPromptIds.filter(id => id !== p.id)
                      )
                    }
                    className="accent-violet-500"
                  />
                  <span>{p.label}</span>
                </label>
              );
            })}
          </div>
        ) : (
          <div className="text-[11px] text-slate-500">
            No saved prompt templates yet — create versioned prompts in the <span className="text-slate-300">Prompts</span> tab to run prompt ablations.
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-800">
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-slate-400">
            <span>Max Tokens:</span>
            <select
              value={maxTokens ?? ''}
              onChange={e => setMaxTokens(Number(e.target.value))}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-slate-100"
            >
              {[1024, 2048, 4096, 8192, 16384].map(v => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2 text-slate-400">
            <span>Thinking (oMLX):</span>
            <select
              value={enableThinking}
              onChange={e => setEnableThinking(e.target.value as 'default' | 'off' | 'on')}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
            >
              <option value="default">Model Default</option>
              <option value="off">Off (direct answer)</option>
              <option value="on">On (reasoning)</option>
            </select>
          </label>
          <label
            className="flex items-center gap-2 text-slate-400"
            title="Repeat each position this many times per configuration; analytics then report tighter 95% intervals."
          >
            <span>Samples / position:</span>
            <select
              value={nSamples}
              onChange={e => setNSamples(Number(e.target.value))}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
            >
              {[1, 3, 5, 10].map(v => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </select>
          </label>
        </div>
        <button
          disabled={launching || matrixSize === 0}
          onClick={handleRunMatrix}
          className="px-4 py-2 rounded-lg bg-sky-600 hover:bg-sky-500 disabled:opacity-45 text-white font-semibold"
        >
          {launching ? 'Queuing Matrix...' : `Run ${matrixSize} Experiment(s)`}
        </button>
      </div>
    </div>
  );
};
