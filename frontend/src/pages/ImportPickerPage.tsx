import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api/client';
import { BackgammonBoardSVG } from '../components/board/BackgammonBoardSVG';
import { AddToEvalSet } from '../components/positions/AddToEvalSet';
import { type SampleSet, SampleSetsDialog } from '../components/positions/SampleSetsDialog';
import { Button, Card, Checkbox, EmptyState, FIELD, Field, PageHeader, Select, cx } from '../components/ui/primitives';
import { useNotify } from '../components/ui/toast';
import { useDebounced, useLatest } from '../hooks/useLatest';
import type { BenchmarkSummary, MatchSummary, PositionData } from '../types';
import { plural, scoreLabel } from '../utils/labels';

/** Warn when the .xg parser had to skip records: their moves are missing, and later scores or cubes may be off. */
function skippedNotice(skipped: Record<string, number>): string {
  const total = Object.values(skipped).reduce((sum, n) => sum + n, 0);
  if (!total) return '';
  const byType = Object.entries(skipped).map(([type, n]) => `${n} ${type}`).join(', ');
  return ` ${plural(total, 'record')} could not be read (${byType}): moves may be missing, and later scores or cube values may be wrong.`;
}

interface Props {
  benchmarks: BenchmarkSummary[];
  activeBenchmarkId: number | null;
  onSelectBenchmark: (id: number) => void;
  onRefreshBenchmarks: () => Promise<void>;
  demoButton: React.ReactNode;
}

export const ImportPickerPage: React.FC<Props> = ({ benchmarks, activeBenchmarkId, onSelectBenchmark, onRefreshBenchmarks, demoButton }) => {
  const notify = useNotify();
  const [matches, setMatches] = useState<MatchSummary[] | null>(null);
  const [selectedMatchId, setSelectedMatchId] = useState<number | null>(null);
  const [positions, setPositions] = useState<PositionData[]>([]);
  const [selectedPos, setSelectedPos] = useState<PositionData | null>(null);
  const [hideForced, setHideForced] = useState(true);
  const [contactOnly, setContactOnly] = useState(false);
  const [minEqLoss, setMinEqLoss] = useState('');
  const minEqLossFilter = useDebounced(minEqLoss, 250);
  const latestPositions = useLatest();
  const [gnubgAvail, setGnubgAvail] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [showSamples, setShowSamples] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const loadMatches = useCallback(async () => {
    const ms = await api.listMatches();
    setMatches(ms);
    if (ms.length) setSelectedMatchId(prev => prev ?? ms[0].id);
  }, []);

  useEffect(() => {
    loadMatches().catch(err => notify.error(err, 'Could not load the matches'));
    api.gnubgStatus().then(r => setGnubgAvail(r.available)).catch(() => {});
  }, [loadMatches, notify]);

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
    }).catch(err => notify.error(err, 'Could not load the positions'));
  }, [selectedMatchId, hideForced, contactOnly, minEqLossFilter, latestPositions, notify]);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    try {
      const m = await api.importMatch(file);
      await loadMatches();
      setSelectedMatchId(m.id);
      const skipped = skippedNotice(m.skipped_records);
      notify(`Imported ${m.filename} with ${plural(m.position_count, 'position')}.${skipped}`, skipped ? 'warn' : 'success');
    } catch (err) {
      notify.error(err, 'Import failed');
    } finally {
      setUploading(false);
      e.target.value = '';
    }
  };

  const handleAnalyzeGnubg = async () => {
    if (!selectedPos) return;
    setAnalyzing(true);
    try {
      const updated = await api.analyzePositionGnubg(selectedPos.id, 2);
      setSelectedPos(prev => (prev?.id === updated.id ? updated : prev));
      setPositions(prev => prev.map(p => (p.id === updated.id ? updated : p)));
      notify(`GNU Backgammon found ${plural(updated.candidates.length, 'candidate play')}.`);
    } catch (err) {
      notify.error(err, 'Analysis failed');
    } finally {
      setAnalyzing(false);
    }
  };

  const handleLoadSample = async (sample: SampleSet) => {
    try {
      const res = sample === 'xg_v2' ? await api.seedXgV2Benchmark() : await api.seedStratifiedBenchmark();
      await loadMatches();
      await onRefreshBenchmarks();
      setSelectedMatchId(res.match_id);
      onSelectBenchmark(res.benchmark_id);
      setShowSamples(false);
      notify(`Loaded ${res.name}: ${res.splits.train} train, ${res.splits.dev} dev and ${res.splits.test} test positions.`);
    } catch (err) {
      notify.error(err, 'Could not load the sample');
    }
  };

  const importButton = (
    <Button disabled={uploading} onClick={() => fileInput.current?.click()}>
      {uploading ? 'Reading match…' : 'Import match'}
    </Button>
  );

  return (
    <div className="space-y-4">
      <PageHeader
        title="Positions"
        actions={
          <>
            <Button variant="secondary" onClick={() => setShowSamples(true)}>
              Sample sets…
            </Button>
            {importButton}
          </>
        }
      >
        Import matches (.xg, .sgf, .mat or .bgf), find the interesting decisions, and collect them in an eval set.
      </PageHeader>
      <input ref={fileInput} type="file" aria-label="Match file" accept=".xg,.sgf,.mat,.bgf" className="hidden" onChange={handleUpload} />

      {matches === null ? (
        <p className="py-10 text-center text-muted">Loading matches…</p>
      ) : matches.length === 0 ? (
        <Card>
          <EmptyState
            title="Import your first match"
            action={
              <>
                {importButton}
                <Button variant="secondary" onClick={() => setShowSamples(true)}>
                  Use a sample set
                </Button>
                {demoButton}
              </>
            }
          >
            Files analyzed by eXtreme Gammon work best because they bring engine equities along. The demo also adds sample responses to grade.
          </EmptyState>
        </Card>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          <Card as="section" aria-label="Find a position" className="lg:col-span-5 overflow-hidden lg:sticky lg:top-[4.5rem] flex flex-col lg:max-h-[calc(100vh-5.5rem)]">
            <div className="p-4 space-y-3 border-b border-line">
              <Field label="Match">
                <Select value={selectedMatchId ?? ''} onChange={e => setSelectedMatchId(Number(e.target.value))}>
                  {matches.map(m => (
                    <option key={m.id} value={m.id}>
                      {m.filename} · {plural(m.position_count, 'position')}
                    </option>
                  ))}
                </Select>
              </Field>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <Checkbox checked={hideForced} onChange={e => setHideForced(e.target.checked)}>
                  Hide forced moves
                </Checkbox>
                <Checkbox checked={contactOnly} onChange={e => setContactOnly(e.target.checked)}>
                  Contact only
                </Checkbox>
                <label className="inline-flex items-center gap-2" title="Equity the played move gave up against the best play">
                  Error of at least
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={minEqLoss}
                    onChange={e => setMinEqLoss(e.target.value)}
                    placeholder="0.05"
                    className={cx(FIELD, 'w-20!')}
                  />
                </label>
              </div>
              <div className="text-muted">{plural(positions.length, 'position')} found</div>
            </div>
            {positions.length === 0 ? (
              <EmptyState title="No position matches">Loosen the filters or choose another match.</EmptyState>
            ) : (
              <ul className="overflow-y-auto max-h-[60vh] lg:max-h-none divide-y divide-line">
                {positions.map(p => {
                  const active = selectedPos?.id === p.id;
                  return (
                    <li key={p.id}>
                      <button
                        type="button"
                        aria-pressed={active}
                        onClick={() => setSelectedPos(p)}
                        className={cx(
                          'w-full text-left px-4 py-2 flex items-center justify-between gap-3 -outline-offset-2',
                          active ? 'bg-accent-tint' : 'hover:bg-raised'
                        )}
                      >
                        <span className="min-w-0">
                          <span className="block font-medium">
                            {p.dice}: <span className="font-mono">{p.recorded_move}</span>
                          </span>
                          <span className="block text-muted">
                            Game {p.game_num}, move {p.move_num} · {scoreLabel(p)} · {plural(p.legal_move_count, 'legal play')}
                          </span>
                        </span>
                        {p.equity_loss !== null && p.equity_loss > 0 && (
                          <span className="shrink-0 tabular-nums font-medium text-warn-ink" title="Equity lost by the played move">
                            −{p.equity_loss.toFixed(3)}
                          </span>
                        )}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>

          <div className="lg:col-span-7 min-w-0 space-y-4">
            {selectedPos ? (
              <>
                <PositionPreview
                  position={selectedPos}
                  onAnalyze={gnubgAvail ? handleAnalyzeGnubg : undefined}
                  analyzing={analyzing}
                />
                <AddToEvalSet
                  position={selectedPos}
                  target={benchmarks.find(b => b.id === activeBenchmarkId) ?? null}
                  onChanged={onRefreshBenchmarks}
                  onCreated={onSelectBenchmark}
                />
              </>
            ) : (
              <Card>
                <EmptyState title="Choose a position">Its board and the engine’s best play appear here.</EmptyState>
              </Card>
            )}
          </div>
        </div>
      )}

      {showSamples && (
        <SampleSetsDialog
          benchmarks={benchmarks}
          onLoad={handleLoadSample}
          onOpen={id => {
            onSelectBenchmark(id);
            setShowSamples(false);
          }}
          onClose={() => setShowSamples(false)}
        />
      )}
    </div>
  );
};

const PositionPreview: React.FC<{ position: PositionData; onAnalyze?: () => void; analyzing: boolean }> = ({ position: p, onAnalyze, analyzing }) => {
  const best = p.candidates[0];
  return (
    <Card as="section" className="p-4 space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold">
            Game {p.game_num}, move {p.move_num}: roll {p.dice}
          </h2>
          <p className="text-soft">
            Played <span className="font-mono text-ink">{p.recorded_move}</span>
            {best ? (
              best.move === p.recorded_move ? ', the best play' : (
                <>
                  . Best is <span className="font-mono text-ink">{best.move}</span> (arrows)
                </>
              )
            ) : (
              '. Not analyzed yet'
            )}
          </p>
          <p className="text-muted">
            {scoreLabel(p)} · Cube {p.cube_value}
            {p.analysis_source && ` · Analysis: ${p.analysis_source}`}
          </p>
        </div>
        {onAnalyze && (
          <Button variant="secondary" disabled={analyzing} onClick={onAnalyze} title="Runs your local GNU Backgammon at 2-ply">
            {analyzing ? 'Analyzing…' : best ? 'Analyze again' : 'Analyze position'}
          </Button>
        )}
      </div>
      <div className="max-w-2xl mx-auto">
        <BackgammonBoardSVG
          board={p.board}
          dice={p.dice}
          cubeValue={p.cube_value}
          homeRight={true}
          showArrows={true}
          isAfterView={false}
          arrows={best?.steps || []}
          hoverInspect={null}
        />
      </div>
      <p className="font-mono text-muted break-all select-all">{p.xgid}</p>
    </Card>
  );
};
