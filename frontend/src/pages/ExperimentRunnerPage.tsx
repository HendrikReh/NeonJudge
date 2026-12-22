import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api/client';
import type {
  AppMeta,
  BenchmarkSummary,
  ExperimentRunStatus,
  ExperimentRunSummary,
  PromptTemplateData,
  ProviderSettings,
  RevealPolicy,
} from '../types';
import { useLatest } from '../hooks/useLatest';
import { ProviderOptions } from '../components/ui/ProviderOptions';
import { BUTTON_SECONDARY, CARD, FIELD, SegmentedControl, cx } from '../components/ui/primitives';

interface Props {
  benchmarks: BenchmarkSummary[];
  activeBenchmarkId: number | null;
  onSelectBenchmark: (id: number) => void;
  onSessionCreated: (sessionId: number) => void;
}

type Task = 'explain' | 'choose_move';

export const ExperimentRunnerPage: React.FC<Props> = ({
  benchmarks,
  activeBenchmarkId,
  onSelectBenchmark,
  onSessionCreated,
}) => {
  const [meta, setMeta] = useState<AppMeta | null>(null);
  const [omlxUrl, setOmlxUrl] = useState('');
  const [omlxKey, setOmlxKey] = useState('');
  const [omlxModels, setOmlxModels] = useState<string[]>([]);
  const [omlxReachable, setOmlxReachable] = useState<boolean | null>(null);
  const [providerStatus, setProviderStatus] = useState<ProviderSettings | null>(null);

  const [openaiKey, setOpenaiKey] = useState('');
  const [anthropicKey, setAnthropicKey] = useState('');
  const [geminiKey, setGeminiKey] = useState('');

  // Selected experiment matrix
  const [selectedModels, setSelectedModels] = useState<Array<{ provider: string; model_id: string }>>([]);
  const [customProvider, setCustomProvider] = useState('omlx');
  const [customModelId, setCustomModelId] = useState('');
  const [promptModes, setPromptModes] = useState<string[]>(['position_only', 'engine_grounded']);
  const [boardReps, setBoardReps] = useState<string[]>(['structured_points']);
  const [savedPrompts, setSavedPrompts] = useState<PromptTemplateData[]>([]);
  const [selectedPromptIds, setSelectedPromptIds] = useState<number[]>([]);
  const [maxTokens, setMaxTokens] = useState<number | null>(null);
  const [enableThinking, setEnableThinking] = useState<'default' | 'off' | 'on'>('default');
  const [nSamples, setNSamples] = useState<number>(1);
  const [task, setTask] = useState<Task>('explain');
  // Blind move selection must not see the answer: the backend lists the prompt modes and formats it blocks.
  const allowed = (id: string) => task === 'explain' || !meta?.choose_move_blocked.includes(id);
  const activePromptModes = promptModes.filter(allowed);
  const activeBoardReps = boardReps.filter(allowed);
  const promptMultiplier = Math.max(1, selectedPromptIds.length);
  const matrixSize = selectedModels.length * activePromptModes.length * activeBoardReps.length * promptMultiplier;

  const [runs, setRuns] = useState<ExperimentRunSummary[]>([]);
  const [launching, setLaunching] = useState(false);
  const [importingTraces, setImportingTraces] = useState(false);
  const traceFileInputRef = useRef<HTMLInputElement | null>(null);
  const [sessionName, setSessionName] = useState('Open Coding Session');
  const [revealPolicy, setRevealPolicy] = useState<RevealPolicy>('per_position');
  // Runs to include in a new review session: completed runs by default, the user's ticks override.
  const [runChoice, setRunChoice] = useState<Record<number, boolean>>({});
  const [msg, setMsg] = useState('');
  const runIncluded = (r: ExperimentRunSummary) => runChoice[r.id] ?? r.status === 'completed';
  const includedRunIds = runs.filter(runIncluded).map(r => r.id);

  const latest = useLatest(activeBenchmarkId);
  const loadRuns = useCallback(async () => {
    if (activeBenchmarkId) await latest(api.listRuns(activeBenchmarkId), setRuns);
  }, [activeBenchmarkId, latest]);

  useEffect(() => {
    api.getMeta().then(m => {
      setMeta(m);
      setMaxTokens(prev => prev ?? m.defaults.model.max_tokens);
      setSelectedModels(prev => (prev.length ? prev : m.defaults.mock_models.map(model_id => ({ provider: 'mock', model_id }))));
      setOmlxUrl(prev => prev || m.defaults.omlx_base_url);
    }).catch(() => {});
    api.getProviderSettings().then(s => {
      setProviderStatus(s);
      setOmlxUrl(s.omlx_base_url);
    }).catch(() => {});
    api.listPrompts().then(setSavedPrompts).catch(() => {});
  }, []);

  useEffect(() => {
    loadRuns().catch(() => {});
  }, [loadRuns]);

  // Runs execute in the background: poll while any is queued or running.
  const hasActiveRuns = runs.some(r => ACTIVE.includes(r.status));
  useEffect(() => {
    if (!hasActiveRuns) return;
    const timer = window.setInterval(() => loadRuns().catch(() => {}), meta?.ui.run_poll_interval_ms ?? 1500);
    return () => window.clearInterval(timer);
  }, [hasActiveRuns, loadRuns, meta]);

  const handleRunAction = async (action: () => Promise<unknown>) => {
    try {
      await action();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : String(err));
    }
    await loadRuns().catch(() => {});
  };

  const handleDiscoverOmlx = async () => {
    setMsg('Discovering local oMLX models...');
    const payload: Record<string, string> = { omlx_base_url: omlxUrl };
    if (omlxKey.trim()) payload.omlx_api_key = omlxKey.trim();
    const updated = await api.updateProviderSettings(payload);
    setProviderStatus(updated);
    if (omlxKey.trim()) setOmlxKey('');
    const res = await api.discoverOmlxModels(omlxUrl);
    setOmlxReachable(res.reachable);
    setOmlxModels(res.models);
    setMsg(
      res.reachable
        ? `Connected to oMLX (${res.models.length} model(s) discovered).`
        : `oMLX not reachable at ${res.base_url} (${res.error}). Start oMLX locally or use Mock/Hyperscaler models.`
    );
  };

  const handleSaveProviders = async () => {
    const payload: Record<string, string> = { omlx_base_url: omlxUrl };
    if (omlxKey.trim()) payload.omlx_api_key = omlxKey.trim();
    if (openaiKey.trim()) payload.openai_api_key = openaiKey.trim();
    if (anthropicKey.trim()) payload.anthropic_api_key = anthropicKey.trim();
    if (geminiKey.trim()) payload.gemini_api_key = geminiKey.trim();
    const updated = await api.updateProviderSettings(payload);
    setProviderStatus(updated);
    setOmlxKey('');
    setOpenaiKey('');
    setAnthropicKey('');
    setGeminiKey('');
    setMsg('Provider settings saved for this local session.');
  };

  const addModel = (provider: string, model_id: string) => {
    if (!model_id.trim()) return;
    if (selectedModels.some(m => m.provider === provider && m.model_id === model_id.trim())) return;
    setSelectedModels([...selectedModels, { provider, model_id: model_id.trim() }]);
  };

  const handleRunMatrix = async () => {
    if (!activeBenchmarkId) {
      setMsg('Select an Eval Set first.');
      return;
    }
    setLaunching(true);
    try {
      const thinkingFlag = enableThinking === 'default' ? null : enableThinking === 'on';
      const res = await api.runExperiments({
        benchmark_id: activeBenchmarkId,
        models: selectedModels.map(m => ({ ...m, ...(maxTokens ? { max_tokens: maxTokens } : {}), enable_thinking: thinkingFlag })),
        prompt_modes: activePromptModes,
        board_reps: activeBoardReps,
        prompt_template_ids: selectedPromptIds,
        framing_mode: task === 'choose_move' ? 'choose_move' : undefined,
        n_samples: nSamples,
      });
      await loadRuns();
      setMsg(`Queued ${res.runs_created} experiment run(s). They run in the background; every response passes the deterministic code checks.`);
    } catch (err) {
      setMsg(`Run error: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLaunching(false);
    }
  };

  const handleCreateReviewSession = async () => {
    if (!activeBenchmarkId || includedRunIds.length === 0) return;
    try {
      const s = await api.createSession({
        benchmark_id: activeBenchmarkId,
        name: sessionName.trim() || 'Open Coding Session',
        blind_mode: true,
        reveal_policy: revealPolicy,
        // Every run ticked: send no filter, so responses of runs added later are not left out by accident.
        ...(includedRunIds.length < runs.length ? { run_ids: includedRunIds } : {}),
      });
      onSessionCreated(s.id);
    } catch (err) {
      setMsg(`Review session error: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const handleExportBenchmarkInputs = async () => {
    if (!activeBenchmarkId) {
      setMsg('Select an Eval Set first.');
      return;
    }
    try {
      const manifest = await api.exportBenchmarkInputs(activeBenchmarkId);
      const blob = new Blob([JSON.stringify(manifest, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `benchmark_${activeBenchmarkId}_inputs.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setMsg(`Exported benchmark #${activeBenchmarkId} inputs (${manifest.item_count ?? 0} positions) for external runs.`);
    } catch (err) {
      setMsg(`Export error: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const handleImportExternalTraces = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setImportingTraces(true);
    try {
      const raw = await file.text();
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        throw new Error('Expected a JSON object with model_id and traces[].');
      }
      const payload: Record<string, unknown> = { ...parsed };
      if (payload.benchmark_id == null) {
        if (!activeBenchmarkId) {
          throw new Error('Select an Eval Set first or include benchmark_id in the JSON file.');
        }
        payload.benchmark_id = activeBenchmarkId;
      }
      const res = await api.importExternalTraces(payload);
      await loadRuns();
      const label = res.run.prompt_label && res.run.prompt_label !== 'built-in' ? ` (${res.run.prompt_label})` : '';
      setMsg(
        `Imported ${res.imported_traces} external trace(s) from ${res.run.source_app || res.run.model_provider}${label}: ` +
          (res.run.aggregates_hidden
            ? 'code-check results are hidden while a blind review session that includes this run is open.'
            : `${res.run.code_eval_pass_count}/${res.run.response_count} passed deterministic code checks.`)
      );
    } catch (err) {
      setMsg(`Trace import error: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setImportingTraces(false);
      if (traceFileInputRef.current) traceFileInputRef.current.value = '';
    }
  };

  return (
    <div className="space-y-4 text-xs">
      <div className={cx(CARD, 'p-4 flex flex-wrap items-center justify-between gap-3')}>
        <div>
          <h2 className="text-sm font-semibold">2. Experiment Matrix Runner (oMLX + Hyperscalers + Code Evals)</h2>
          <p className="text-slate-400">
            Test Models × Prompt Modes (Position-Only vs. Engine-Grounded) × Board Representations. Deterministic code checks run automatically on every output.
          </p>
        </div>
        <select
          value={activeBenchmarkId ?? ''}
          onChange={e => onSelectBenchmark(Number(e.target.value))}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5"
        >
          {benchmarks.map(b => (
            <option key={b.id} value={b.id}>
              {b.name} ({b.item_count} pos)
            </option>
          ))}
        </select>
      </div>

      {msg && <div className="px-3.5 py-2 rounded-lg border border-sky-800 bg-sky-950/50 text-sky-200">{msg}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Left: oMLX + API Keys */}
        <div className="lg:col-span-5 space-y-3">
          <div className={cx(CARD, 'p-4 space-y-3')}>
            <h3 className="text-sm font-semibold">Local oMLX (Apple Silicon) &amp; Hyperscaler Keys</h3>
            <div className="space-y-1">
              <label className="text-slate-400">oMLX OpenAI-Compatible Base URL</label>
              <div className="flex gap-2">
                <input value={omlxUrl} onChange={e => setOmlxUrl(e.target.value)} className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono" />
                <button onClick={handleDiscoverOmlx} className="px-3 py-1.5 rounded-lg bg-sky-700 hover:bg-sky-600 text-white font-medium">
                  Discover
                </button>
              </div>
              <input
                type="password"
                value={omlxKey}
                onChange={e => setOmlxKey(e.target.value)}
                placeholder={`oMLX API Key ${providerStatus?.has_omlx_key ? '(configured)' : '(optional)'}`}
                className={FIELD}
              />
              {omlxReachable !== null && (
                <div className={omlxReachable ? 'text-emerald-400' : 'text-amber-400'}>
                  {omlxReachable ? `Online: ${omlxModels.length} model(s) found` : 'Offline (check oMLX port)'}
                </div>
              )}
              {omlxModels.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {omlxModels.map(mid => (
                    <button key={mid} onClick={() => addModel('omlx', mid)} className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 hover:border-sky-500 font-mono">
                      + {mid}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 gap-2 pt-2 border-t border-slate-800">
              <input type="password" value={openaiKey} onChange={e => setOpenaiKey(e.target.value)} placeholder={`OpenAI API Key ${providerStatus?.has_openai_key ? '(configured)' : ''}`} className={FIELD} />
              <input type="password" value={anthropicKey} onChange={e => setAnthropicKey(e.target.value)} placeholder={`Anthropic API Key ${providerStatus?.has_anthropic_key ? '(configured)' : ''}`} className={FIELD} />
              <input type="password" value={geminiKey} onChange={e => setGeminiKey(e.target.value)} placeholder={`Google Gemini API Key ${providerStatus?.has_gemini_key ? '(configured)' : ''}`} className={FIELD} />
              <button onClick={handleSaveProviders} className={cx(BUTTON_SECONDARY, 'font-medium')}>
                Save Provider Config
              </button>
            </div>
          </div>

          {/* External System Traces (NeonDojo -> NeonJudge) */}
          <div className={cx(CARD, 'p-4 space-y-2.5')}>
            <h3 className="text-sm font-semibold">External System Traces (NeonDojo → NeonJudge)</h3>
            <p className="text-slate-400">
              Export canonical benchmark positions for <span className="font-mono text-slate-300">NeonDojo</span> (or any external pipeline), then import its finished traces so NeonJudge runs all deterministic code checks and blinded reviews.
            </p>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={!activeBenchmarkId}
                onClick={handleExportBenchmarkInputs}
                className={cx(BUTTON_SECONDARY, 'flex-1 font-medium disabled:opacity-45')}
              >
                Export Inputs (.json)
              </button>
              <button
                type="button"
                disabled={importingTraces || !activeBenchmarkId}
                onClick={() => traceFileInputRef.current?.click()}
                className="flex-1 px-3 py-1.5 rounded-lg bg-violet-700 hover:bg-violet-600 disabled:opacity-45 text-white font-medium"
              >
                {importingTraces ? 'Importing...' : 'Import Traces (.json)'}
              </button>
              <input
                ref={traceFileInputRef}
                type="file"
                accept="application/json,.json"
                onChange={handleImportExternalTraces}
                className="hidden"
              />
            </div>
          </div>

          {/* Launch Blinded Open Coding Session */}
          <div className={cx(CARD, 'p-4 space-y-2.5')}>
            <h3 className="text-sm font-semibold">Start Blinded Open Coding Session</h3>
            <p className="text-slate-400">Shuffles model aliases independently per position so you can evaluate traces without brand bias.</p>
            <input value={sessionName} onChange={e => setSessionName(e.target.value)} className={FIELD} />
            <select value={revealPolicy} onChange={e => setRevealPolicy(e.target.value as RevealPolicy)} className={FIELD}>
              <option value="per_position">Reveal Per Position (default)</option>
              <option value="strict_blind">Strict Blind (lock identities until finalized)</option>
            </select>
            {runs.length > 0 && (
              <fieldset className="min-w-0 space-y-1">
                <legend className="text-slate-400">
                  Runs to review ({includedRunIds.length}/{runs.length}) · completed runs are ticked by default
                </legend>
                <div className="max-h-40 overflow-y-auto rounded-lg border border-slate-800 divide-y divide-slate-800">
                  {runs.map(r => (
                    <label key={r.id} className="flex items-center gap-2 px-2 py-1 font-mono text-[11px] cursor-pointer hover:bg-slate-900">
                      <input
                        type="checkbox"
                        checked={runIncluded(r)}
                        onChange={e => setRunChoice(prev => ({ ...prev, [r.id]: e.target.checked }))}
                      />
                      <span className="flex-1 min-w-0 truncate" title={`${r.model_provider}: ${r.model_label} · ${r.prompt_mode} · ${r.board_rep}`}>
                        {r.model_label} · {r.prompt_mode} · {r.board_rep}
                      </span>
                      <span className={cx('shrink-0', r.status === 'completed' ? 'text-emerald-400' : 'text-amber-400')}>{r.status}</span>
                    </label>
                  ))}
                </div>
              </fieldset>
            )}
            <button
              onClick={handleCreateReviewSession}
              disabled={includedRunIds.length === 0}
              className="w-full py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 disabled:cursor-not-allowed text-white font-semibold"
            >
              {runs.length === 0
                ? 'No runs to review yet'
                : includedRunIds.length === 0
                  ? 'Tick at least one run to review'
                  : 'Launch Blinded Trace Review →'}
            </button>
          </div>
        </div>

        {/* Right: Matrix Builder + Runs Table */}
        <div className="lg:col-span-7 space-y-3">
          <div className={cx(CARD, 'p-4 space-y-3')}>
            <h3 className="text-sm font-semibold">Configure Experiment Matrix</h3>
            <div>
              <div className="text-slate-400 mb-1.5">Models in Run ({selectedModels.length})</div>
              <div className="flex flex-wrap gap-1.5 mb-2">
                {selectedModels.map((m, i) => (
                  <span key={`${m.provider}-${m.model_id}`} className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-800 border border-slate-700 font-mono">
                    <span className="text-sky-400">{m.provider}:</span>{m.model_id}
                    <button onClick={() => setSelectedModels(selectedModels.filter((_, idx) => idx !== i))} className="text-slate-400 hover:text-rose-400">✕</button>
                  </span>
                ))}
              </div>
              <div className="flex flex-wrap gap-2">
                <select value={customProvider} onChange={e => setCustomProvider(e.target.value)} className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5">
                  <ProviderOptions providers={meta?.providers ?? []} />
                </select>
                <input value={customModelId} onChange={e => setCustomModelId(e.target.value)} placeholder="e.g. mlx-community/Qwen3-32B-4bit or claude-opus-5-5" className="flex-1 min-w-[200px] rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono" />
                <button onClick={() => { addModel(customProvider, customModelId); setCustomModelId(''); }} className={BUTTON_SECONDARY}>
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

          <div className={cx(CARD, 'overflow-hidden')}>
            <div className="px-4 py-2.5 border-b border-slate-800 font-semibold">Experiment Runs ({runs.length})</div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400 bg-slate-950/60">
                    <th className="py-2 px-3">Model</th>
                    <th className="py-2 px-2">Prompt</th>
                    <th className="py-2 px-2">Board Rep</th>
                    <th className="py-2 px-2 text-right">Code Evals</th>
                    <th className="py-2 px-3 text-right">Speed / Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map(r => (
                    <tr key={r.id} className="border-b border-slate-800/70">
                      <td className="py-2 px-3 font-mono">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span>
                            {r.model_provider}: <span className="text-slate-100">{r.model_label}</span>
                          </span>
                          {r.imported && (
                            <span className="px-1.5 py-0.5 rounded bg-violet-950/70 border border-violet-700/60 text-[10px] text-violet-200">
                              imported
                            </span>
                          )}
                        </div>
                        <RunProgress run={r} onAction={handleRunAction} />
                        {r.run_error && (
                          <div className="text-[11px] text-rose-400 break-words max-w-[340px]">Run stopped: {r.run_error}</div>
                        )}
                        {r.error_count != null && r.error_count > 0 && (
                          <div className="text-[11px] text-rose-400 truncate max-w-[340px]" title={r.first_error || ''}>
                            {r.error_count} error(s): {r.first_error}
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-2 font-mono text-slate-300">
                        <div>{r.prompt_mode}</div>
                        {r.prompt_label && r.prompt_label !== 'built-in' && (
                          <div className="text-[11px] text-violet-300">prompt {r.prompt_label}</div>
                        )}
                      </td>
                      <td className="py-2 px-2 font-mono text-slate-300">{r.board_rep}</td>
                      <td className="py-2 px-2 text-right font-mono">
                        {r.aggregates_hidden ? (
                          <span
                            className="text-slate-500"
                            title="Pass and error counts are hidden while a blind review session that includes this run is open."
                          >
                            hidden
                          </span>
                        ) : (
                          <span className={r.code_eval_pass_count === r.response_count ? 'text-emerald-400' : 'text-rose-400'}>
                            {r.code_eval_pass_count}/{r.response_count} pass
                          </span>
                        )}
                      </td>
                      <td className="py-2 px-3 text-right font-mono text-slate-400">
                        {r.avg_tps} tok/s · ${r.total_cost_usd.toFixed(3)}
                      </td>
                    </tr>
                  ))}
                  {runs.length === 0 && (
                    <tr>
                      <td colSpan={5} className="py-6 text-center text-slate-500">No runs yet for this Eval Set.</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

const ACTIVE: ExperimentRunStatus[] = ['queued', 'running'];
const RESUMABLE: ExperimentRunStatus[] = ['cancelled', 'interrupted', 'failed'];
const STATUS_STYLE: Record<ExperimentRunStatus, string> = {
  queued: 'text-slate-400',
  running: 'text-sky-300',
  completed: 'text-emerald-400',
  completed_with_errors: 'text-amber-300',
  cancelled: 'text-slate-400',
  interrupted: 'text-amber-300',
  failed: 'text-rose-400',
};

/** Status, a progress bar while active, and Cancel / Resume for a background run. */
const RunProgress: React.FC<{
  run: ExperimentRunSummary;
  onAction: (action: () => Promise<unknown>) => void;
}> = ({ run, onAction }) => {
  const pct = run.expected_responses ? Math.round((100 * run.response_count) / run.expected_responses) : 0;
  const active = ACTIVE.includes(run.status);
  return (
    <div className="max-w-[340px] text-[11px] space-y-1">
      <div className="flex items-center gap-2">
        <span className={STATUS_STYLE[run.status] ?? 'text-slate-400'}>{run.status.replace(/_/g, ' ')}</span>
        <span className="text-slate-400">
          {run.response_count}/{run.expected_responses}
          {run.n_samples > 1 && ` (${run.n_samples}× per position)`}
        </span>
      </div>
      {(active || RESUMABLE.includes(run.status)) && (
        <div className="flex items-center gap-2">
          <div className="h-1.5 flex-1 rounded-full bg-slate-800 overflow-hidden">
            <div className="h-full bg-sky-500 transition-all" style={{ width: `${pct}%` }} />
          </div>
          {active ? (
            <button onClick={() => onAction(() => api.cancelRun(run.id))} className="text-rose-300 hover:text-rose-200">
              Cancel
            </button>
          ) : (
            <button onClick={() => onAction(() => api.resumeRun(run.id))} className="text-sky-300 hover:text-sky-200">
              Resume
            </button>
          )}
        </div>
      )}
    </div>
  );
};
