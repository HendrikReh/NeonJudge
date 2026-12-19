import React from 'react';
import type { BenchmarkItemData, HoverInspect, ResponseReviewData } from '../../types';
import { BackgammonBoardSVG } from '../board/BackgammonBoardSVG';
import { Card, SegmentedControl } from '../ui/primitives';

export type BoardView = 'before' | 'after';

export const LOCKED_HINT =
  'Locked after reveal: verdicts, concept checks and rankings are frozen. Notes and failure modes stay editable.';

interface Props {
  item: BenchmarkItemData;
  boardView: BoardView;
  onBoardView: (view: BoardView) => void;
  showArrows: boolean;
  onShowArrows: (show: boolean) => void;
  homeRight: boolean;
  onToggleHome: () => void;
  selectedCandIdx: number;
  onSelectCandidate: (idx: number) => void;
  hoverInspect: HoverInspect | null;
  activeReview: ResponseReviewData | null;
  gradingLocked: boolean;
  onToggleConcept: (rev: ResponseReviewData, conceptId: string) => void;
  onCopyXgid: (xgid: string) => void;
}

/** Left column: sticky board with before/after view, engine candidates, and binary key-concept sub-checks. */
export const BoardPanel: React.FC<Props> = ({
  item,
  boardView,
  onBoardView,
  showArrows,
  onShowArrows,
  homeRight,
  onToggleHome,
  selectedCandIdx,
  onSelectCandidate,
  hoverInspect,
  activeReview,
  gradingLocked,
  onToggleConcept,
  onCopyXgid,
}) => {
  const pos = item.position;
  const cand = pos.candidates[selectedCandIdx] || pos.candidates[0];
  const displayBoard = boardView === 'after' && cand?.resulting_board ? cand.resulting_board : pos.board;
  const pointCount = (pt: number) => displayBoard.points[pt];

  return (
    <section className="lg:col-span-5 lg:sticky lg:top-16 space-y-3">
      <Card className="overflow-hidden">
        <div className="px-3.5 py-2 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="px-2 py-0.5 rounded bg-sky-950 text-sky-200 border border-sky-800 font-semibold">
              {pos.match_length > 0 ? `${pos.away_player}a / ${pos.away_opp}a${pos.crawford ? ' Craw' : ''}` : 'Money'}
            </span>
            <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-700 font-mono">
              Roll {pos.dice} · Cube {pos.cube_value}
            </span>
            <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-700 font-mono text-slate-400">
              split:{item.dataset_split}
            </span>
          </div>
          <button
            onClick={() => onCopyXgid(pos.xgid)}
            className="px-2 py-0.5 rounded bg-slate-950 border border-slate-700 hover:border-sky-500 font-mono"
          >
            Copy XGID
          </button>
        </div>

        <div className="px-3.5 py-1.5 border-b border-slate-800 bg-slate-950/60 flex flex-wrap items-center justify-between gap-2">
          <SegmentedControl
            size="sm"
            value={boardView}
            onChange={onBoardView}
            options={[
              { value: 'before', label: 'Before (B)' },
              { value: 'after', label: 'After (A)' },
            ]}
          />
          <div className="flex items-center gap-2">
            <label className="inline-flex items-center gap-1 cursor-pointer">
              <input type="checkbox" checked={showArrows} onChange={e => onShowArrows(e.target.checked)} className="accent-sky-500" />
              Arrows (V)
            </label>
            <button onClick={onToggleHome} className="px-2 py-0.5 rounded border border-slate-700 bg-slate-900">
              Home: {homeRight ? 'Right' : 'Left'} (O)
            </button>
          </div>
        </div>

        <div className="px-3.5 py-1.5 border-b border-slate-800 bg-slate-950 text-slate-400">
          {hoverInspect ? (
            <span className={hoverInspect.type === 'illegal' ? 'text-rose-400 font-semibold' : 'text-sky-300 font-medium'}>
              {hoverInspect.type === 'illegal'
                ? `ILLEGAL MOVE (${hoverInspect.label}): ${hoverInspect.reason}`
                : hoverInspect.type === 'move'
                ? `${hoverInspect.reason}`
                : `Inspecting ${hoverInspect.label}: You=${pointCount(hoverInspect.point || 0) > 0 ? pointCount(hoverInspect.point || 0) : 0}, Opp=${pointCount(hoverInspect.point || 0) < 0 ? Math.abs(pointCount(hoverInspect.point || 0)) : 0}`}
            </span>
          ) : (
            <span>Hover any move/point chip in the explanation to verify on board.</span>
          )}
        </div>

        <div className="p-3 bg-slate-950/50">
          <BackgammonBoardSVG
            board={displayBoard}
            dice={pos.dice}
            cubeValue={pos.cube_value}
            homeRight={homeRight}
            showArrows={showArrows}
            isAfterView={boardView === 'after'}
            arrows={cand?.steps || []}
            hoverInspect={hoverInspect}
          />
          <div className="mt-2 grid grid-cols-3 gap-2">
            <PipStat label="You (Blue)" value={displayBoard.you_pips} />
            <PipStat label="Pip Diff" value={displayBoard.pip_diff >= 0 ? `+${displayBoard.pip_diff}` : displayBoard.pip_diff} />
            <PipStat label="Opp (Ivory)" value={displayBoard.opp_pips} />
          </div>
        </div>
      </Card>

      {/* Clickable Engine Candidate Reference */}
      <Card className="overflow-hidden">
        <div className="px-3.5 py-2 border-b border-slate-800 font-semibold flex justify-between">
          <span>Candidate Moves ({pos.analysis_source}) · Click to preview</span>
          <span className="font-mono text-sky-400">Target: {item.target_move}</span>
        </div>
        <table className="w-full text-left border-collapse">
          <tbody>
            {pos.candidates.map((c, idx) => (
              <tr
                key={idx}
                onClick={() => onSelectCandidate(idx)}
                className={`cursor-pointer border-b border-slate-800/70 transition ${
                  idx === selectedCandIdx ? 'bg-sky-950/60 font-semibold' : 'hover:bg-slate-800/50'
                }`}
              >
                <td className="py-1.5 px-3 font-mono">{c.rank}. {c.move}</td>
                <td className="py-1.5 px-2 text-right font-mono">{c.equity !== null ? `${c.equity >= 0 ? '+' : ''}${c.equity.toFixed(3)}` : '—'}</td>
                <td className="py-1.5 px-2 text-right font-mono text-slate-400">{c.diff !== null ? c.diff.toFixed(3) : ''}</td>
                <td className="py-1.5 px-3 text-right font-mono text-slate-400">
                  {c.win_pct !== null ? `${c.win_pct}/${c.gammon_pct}/${c.bg_pct}` : ''}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {/* Binary Key Concept Sub-Checks (optional, Hamel binary decomposition) */}
      {item.gold_checklist.length > 0 && activeReview && (
        <Card className="overflow-hidden">
          <div className="px-3.5 py-2 border-b border-slate-800 flex justify-between items-center">
            <span className="font-semibold">
              Binary Sub-Checks · {activeReview.revealed ? activeReview.model_id : activeReview.blind_alias}
            </span>
            <span className="font-mono text-emerald-400">
              {activeReview.checked_concepts.length}/{item.gold_checklist.length}
            </span>
          </div>
          <div className="p-2.5 space-y-1.5">
            {item.gold_checklist.map(gc => {
              const checked = activeReview.checked_concepts.includes(gc.id);
              return (
                <label
                  key={gc.id}
                  className={`flex items-start gap-2 p-2 rounded-lg border cursor-pointer ${
                    checked ? 'border-emerald-700 bg-emerald-950/30' : 'border-slate-800 bg-slate-950/60'
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => onToggleConcept(activeReview, gc.id)}
                    disabled={gradingLocked}
                    title={gradingLocked ? LOCKED_HINT : undefined}
                    className="mt-0.5 accent-emerald-500"
                  />
                  <span>{gc.text}</span>
                </label>
              );
            })}
          </div>
        </Card>
      )}
    </section>
  );
};

const PipStat: React.FC<{ label: string; value: React.ReactNode }> = ({ label, value }) => (
  <div className="px-2.5 py-1.5 rounded bg-slate-900 border border-slate-800 flex justify-between">
    <span className="text-slate-400">{label}</span>
    <span className="font-mono font-semibold">{value}</span>
  </div>
);
