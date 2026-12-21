import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client';
import { BackgammonBoardSVG } from '../components/board/BackgammonBoardSVG';
import { useDebounced, useLatest } from '../hooks/useLatest';
import type { BenchmarkSummary, DatasetSplit, ItemFraming, MatchSummary, PositionData } from '../types';
import { BUTTON_PRIMARY, CARD, FIELD, cx } from '../components/ui/primitives';

const ARCHETYPES = [
  'Opening',
  'Blitz',
  'Prime',
  'Holding',
  'Backgame',
  'Contact',
  'Race / Bearoff',
  'Match-Score Critical',
];

/** Warn when the .xg parser had to skip records: their moves are missing, and later scores or cubes may be off. */
function skippedNotice(skipped: Record<string, number>): string {
  const total = Object.values(skipped).reduce((sum, n) => sum + n, 0);
  if (!total) return '';
  const byType = Object.entries(skipped).map(([type, n]) => `${n} ${type}`).join(', ');
  return ` Warning: ${total} unreadable record(s) skipped (${byType}); moves may be missing, and later scores or cube values may be wrong.`;
}

interface Props {
  benchmarks: BenchmarkSummary[];
  activeBenchmarkId: number | null;
  onSelectBenchmark: (id: number) => void;
  onRefreshBenchmarks: () => Promise<void>;
}

export const ImportPickerPage: React.FC<Props> = ({
  benchmarks,
  activeBenchmarkId,
  onSelectBenchmark,
  onRefreshBenchmarks,
}) => {
  const [matches, setMatches] = useState<MatchSummary[]>([]);
  const [selectedMatchId, setSelectedMatchId] = useState<number | null>(null);
  const [positions, setPositions] = useState<PositionData[]>([]);
  const [selectedPos, setSelectedPos] = useState<PositionData | null>(null);
  const [hideForced, setHideForced] = useState(true);
  const [contactOnly, setContactOnly] = useState(false);
  const [minEqLoss, setMinEqLoss] = useState('');
  const minEqLossFilter = useDebounced(minEqLoss, 250);
  const latestPositions = useLatest();
  const [gnubgAvail, setGnubgAvail] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');
  const [uploading, setUploading] = useState(false);
  const [seedingStratified, setSeedingStratified] = useState(false);

  // Curate bookmark form
  const [newBmName, setNewBmName] = useState('');
  const [framing, setFraming] = useState<ItemFraming>('contrast');
  const [split, setSplit] = useState<DatasetSplit>('dev');
  const [tags, setTags] = useState<string[]>(['Prime']);
  const [conceptsText, setConceptsText] = useState('');

  const loadMatches = useCallback(async () => {
    const ms = await api.listMatches();
    setMatches(ms);
    if (ms.length) setSelectedMatchId(prev => prev ?? ms[0].id);
  }, []);

  useEffect(() => {
    loadMatches().catch(() => {});
    api.gnubgStatus().then(r => setGnubgAvail(r.available)).catch(() => {});
  }, [loadMatches]);

  useEffect(() => {
    if (!selectedMatchId) return;
    const request = api.listMatchPositions(selectedMatchId, {
      hide_forced: hideForced,
      contact_only: contactOnly,
      min_equity_loss: minEqLossFilter ? Number(minEqLossFilter) : undefined,
    });
    latestPositions(request, list => {
      setPositions(list);
      setSelectedPos(list[0] ?? null);
    }).catch(err => setStatusMsg(String(err)));
  }, [selectedMatchId, hideForced, contactOnly, minEqLossFilter, latestPositions]);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setStatusMsg('');
    try {
      const m = await api.importMatch(file);
      await loadMatches();
      setSelectedMatchId(m.id);
      setStatusMsg(`Imported ${m.filename} (${m.format.toUpperCase()}) — ${m.position_count} positions extracted.${skippedNotice(m.skipped_records)}`);
    } catch (err) {
      setStatusMsg(`Import error: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setUploading(false);
      e.target.value = '';
    }
  };

  const handleCreateBenchmark = async () => {
    if (!newBmName.trim()) return;
    const bm = await api.createBenchmark(newBmName.trim(), 'Curated backgammon checkerplay eval set');
    setNewBmName('');
    await onRefreshBenchmarks();
    onSelectBenchmark(bm.id);
    setStatusMsg(`Created eval set "${bm.name}".`);
  };

  const handleBookmark = async () => {
    if (!selectedPos || !activeBenchmarkId) {
      setStatusMsg('Select or create a target Eval Set first.');
      return;
    }
    const concepts = conceptsText
      .split('\n')
      .map(s => s.trim())
      .filter(Boolean)
      .map((text, idx) => ({ id: `gc${idx + 1}`, text, core: true }));

    await api.addBenchmarkItem(activeBenchmarkId, {
      position_id: selectedPos.id,
      framing_mode: framing,
      dataset_split: split,
      archetype_tags: tags,
      gold_checklist: concepts,
    });
    await onRefreshBenchmarks();
    setConceptsText('');
    setStatusMsg(`Bookmarked Game ${selectedPos.game_num} Move ${selectedPos.move_num} (${selectedPos.dice}) to Eval Set [${split}].`);
  };

  const handleAnalyzeGnubg = async () => {
    if (!selectedPos) return;
    try {
      const updated = await api.analyzePositionGnubg(selectedPos.id, 2);
      setSelectedPos(updated);
      setPositions(prev => prev.map(p => (p.id === updated.id ? updated : p)));
      setStatusMsg(`Analyzed with local gnubg (${updated.candidates.length} candidates).`);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const handleSeedStratified = async (variant: 'v1' | 'xg_v2' = 'v1') => {
    setSeedingStratified(true);
    setStatusMsg('');
    try {
      const res =
        variant === 'xg_v2'
          ? await api.seedXgV2Benchmark()
          : await api.seedStratifiedBenchmark();
      await loadMatches();
      await onRefreshBenchmarks();
      setSelectedMatchId(res.match_id);
      onSelectBenchmark(res.benchmark_id);
      setStatusMsg(
        `Loaded "${res.name}" (${res.item_count} positions: ${res.splits.train} train / ${res.splits.dev} dev / ${res.splits.test} test).`
      );
    } catch (err) {
      setStatusMsg(`Load error: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSeedingStratified(false);
    }
  };

  const previewCand = selectedPos?.candidates?.[0];

  return (
    <div className="space-y-4">
      {/* Top Bar: Upload + Target Eval Set */}
      <div className={cx(CARD, 'p-4 flex flex-wrap items-center justify-between gap-3')}>
        <div>
          <h2 className="text-sm font-semibold">1. Match Import &amp; Curated Move Picker</h2>
          <p className="text-xs text-slate-400">
            Import <span className="font-mono text-slate-200">.xg, .sgf, .mat, .bgf</span> matches, filter out forced moves, and bookmark positions into a reusable Eval Set (with train/dev/test splits).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <label className={cx(BUTTON_PRIMARY, 'cursor-pointer transition')}>
            {uploading ? 'Parsing...' : 'Upload Match (.xg / .sgf / .mat / .bgf)'}
            <input type="file" accept=".xg,.sgf,.mat,.bgf" className="hidden" onChange={handleUpload} />
          </label>
          <button
            disabled={seedingStratified}
            onClick={() => handleSeedStratified('v1')}
            className="px-3 py-1.5 rounded-lg bg-violet-600 hover:bg-violet-500 disabled:opacity-50 text-white font-medium transition"
          >
            {seedingStratified ? 'Loading...' : 'Load Stratified v1 (GNUbg)'}
          </button>
          <button
            disabled={seedingStratified}
            onClick={() => handleSeedStratified('xg_v2')}
            className="px-3 py-1.5 rounded-lg bg-fuchsia-600 hover:bg-fuchsia-500 disabled:opacity-50 text-white font-medium transition"
          >
            {seedingStratified ? 'Loading...' : 'Load Real XG Blunders v2 (18)'}
          </button>
          <span className={`px-2.5 py-1.5 rounded-lg border text-xs ${gnubgAvail ? 'border-emerald-700 bg-emerald-950/50 text-emerald-300' : 'border-slate-700 bg-slate-950 text-slate-400'}`}>
            gnubg CLI: {gnubgAvail ? 'Ready' : 'Not installed (Position-Only OK)'}
          </span>
        </div>
      </div>

      {statusMsg && (
        <div className="px-3.5 py-2 rounded-lg border border-sky-800 bg-sky-950/50 text-sky-200 text-xs">{statusMsg}</div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* Left: Matches + Filtered Position List */}
        <div className="lg:col-span-5 space-y-3">
          <div className={cx(CARD, 'p-3 space-y-2.5 text-xs')}>
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold">Imported Matches ({matches.length})</span>
              <select
                value={selectedMatchId ?? ''}
                onChange={e => setSelectedMatchId(Number(e.target.value))}
                className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs max-w-[240px]"
              >
                {matches.map(m => (
                  <option key={m.id} value={m.id}>
                    {m.filename} ({m.format.toUpperCase()} · {m.position_count} pos)
                  </option>
                ))}
              </select>
            </div>
            <div className="flex flex-wrap items-center gap-3 pt-2 border-t border-slate-800">
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" checked={hideForced} onChange={e => setHideForced(e.target.checked)} className="accent-sky-500" />
                Hide forced moves
              </label>
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" checked={contactOnly} onChange={e => setContactOnly(e.target.checked)} className="accent-sky-500" />
                Contact only
              </label>
              <label className="inline-flex items-center gap-1.5">
                Min blunder:
                <input
                  type="number"
                  step="0.01"
                  value={minEqLoss}
                  onChange={e => setMinEqLoss(e.target.value)}
                  placeholder="e.g. 0.04"
                  className="w-20 rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 font-mono"
                />
              </label>
            </div>
          </div>

          <div className={cx(CARD, 'overflow-hidden max-h-[540px] overflow-y-auto')}>
            {positions.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-400">
                No positions match current filters. Upload a match or click "Seed Demo Workspace" in the top bar.
              </div>
            ) : (
              positions.map(p => {
                const active = selectedPos?.id === p.id;
                return (
                  <button
                    key={p.id}
                    onClick={() => setSelectedPos(p)}
                    className={`w-full text-left px-3.5 py-2.5 border-b border-slate-800 text-xs transition flex items-center justify-between gap-2 ${
                      active ? 'bg-sky-950/60 border-l-2 border-l-sky-400' : 'hover:bg-slate-800/60'
                    }`}
                  >
                    <div>
                      <div className="font-medium">
                        G{p.game_num} · M{p.move_num} · <span className="font-mono text-sky-300">{p.dice}</span> →{' '}
                        <span className="font-mono">{p.recorded_move}</span>
                      </div>
                      <div className="text-slate-400">
                        {p.player_name} · {p.match_length > 0 ? `${p.away_player}a-${p.away_opp}a` : 'Money'} · {p.legal_move_count} legal plays
                      </div>
                    </div>
                    <div className="text-right shrink-0">
                      <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 font-mono">
                        {p.analysis_source}
                      </span>
                      {p.equity_loss !== null && p.equity_loss > 0 && (
                        <div className="font-mono text-amber-400 mt-0.5">-{p.equity_loss.toFixed(3)}</div>
                      )}
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Right: Selected Position Preview + Bookmark into Eval Set */}
        <div className="lg:col-span-7 space-y-3">
          {selectedPos ? (
            <>
              <div className={cx(CARD, 'p-3 space-y-2.5')}>
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="font-semibold">
                    Game {selectedPos.game_num}, Move {selectedPos.move_num} — Roll <span className="font-mono text-sky-300">{selectedPos.dice}</span> · Recorded: <span className="font-mono">{selectedPos.recorded_move}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-slate-400">{selectedPos.xgid}</span>
                    {gnubgAvail && (
                      <button onClick={handleAnalyzeGnubg} className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700">
                        Analyze w/ gnubg
                      </button>
                    )}
                  </div>
                </div>
                <BackgammonBoardSVG
                  board={selectedPos.board}
                  dice={selectedPos.dice}
                  cubeValue={selectedPos.cube_value}
                  homeRight={true}
                  showArrows={true}
                  isAfterView={false}
                  arrows={previewCand?.steps || []}
                  hoverInspect={null}
                />
              </div>

              {/* Bookmark into Eval Set Card */}
              <div className={cx(CARD, 'p-4 space-y-3 text-xs')}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold">Bookmark Position into Curated Eval Set</h3>
                  <div className="flex items-center gap-1.5">
                    <select
                      value={activeBenchmarkId ?? ''}
                      onChange={e => onSelectBenchmark(Number(e.target.value))}
                      className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1"
                    >
                      {benchmarks.map(b => (
                        <option key={b.id} value={b.id}>
                          {b.name} ({b.item_count} pos)
                        </option>
                      ))}
                    </select>
                    <input
                      value={newBmName}
                      onChange={e => setNewBmName(e.target.value)}
                      placeholder="New eval set name"
                      className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 w-36"
                    />
                    <button onClick={handleCreateBenchmark} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700">
                      + Create
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="text-slate-400 block mb-1">Question Framing</label>
                    <select value={framing} onChange={e => setFraming(e.target.value as ItemFraming)} className={FIELD}>
                      <option value="contrast">Contrast: Why Best Move beats Alternative</option>
                      <option value="single_best">Single: Why Target Move is correct</option>
                    </select>
                  </div>
                  <div>
                    <label className="text-slate-400 block mb-1">Dataset Split (for TPR/TNR Validation)</label>
                    <select value={split} onChange={e => setSplit(e.target.value as DatasetSplit)} className={FIELD}>
                      <option value="train">train (10–20%: few-shot / prompt examples)</option>
                      <option value="dev">dev (40–45%: judge tuning &amp; iteration)</option>
                      <option value="test">test (40–45%: untouched final check)</option>
                    </select>
                  </div>
                </div>

                <div>
                  <label className="text-slate-400 block mb-1">Game-Phase / Archetype Tags</label>
                  <div className="flex flex-wrap gap-1.5">
                    {ARCHETYPES.map(t => {
                      const on = tags.includes(t);
                      return (
                        <button
                          key={t}
                          onClick={() => setTags(on ? tags.filter(x => x !== t) : [...tags, t])}
                          className={`px-2.5 py-1 rounded-full border transition ${
                            on ? 'bg-sky-900/60 border-sky-500 text-sky-100' : 'bg-slate-950 border-slate-700 text-slate-400'
                          }`}
                        >
                          {t}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div>
                  <label className="text-slate-400 block mb-1">
                    Optional Binary Key Concepts (one per line — Hamel: start minimal, refine after Open Coding!)
                  </label>
                  <textarea
                    rows={2}
                    value={conceptsText}
                    onChange={e => setConceptsText(e.target.value)}
                    placeholder="e.g. Identifies golden 5-point priority&#10;Notes 4a-2a Gammon-Go score leverage"
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs"
                  />
                </div>

                <div className="flex justify-end">
                  <button
                    onClick={handleBookmark}
                    className="px-4 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-medium transition"
                  >
                    Add Position to Eval Set
                  </button>
                </div>
              </div>
            </>
          ) : (
            <div className={cx(CARD, 'p-10 text-center text-xs text-slate-400')}>
              Select a position on the left to inspect its board and bookmark it into an Eval Set.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
