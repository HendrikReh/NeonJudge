import React from 'react';
import type { BenchmarkItemData, HoverInspect } from '../../types';
import { scoreLabel } from '../../utils/labels';
import { BackgammonBoardSVG } from '../board/BackgammonBoardSVG';
import { Button, Card, Checkbox, SegmentedControl, cx } from '../ui/primitives';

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
  onCopyXgid: (xgid: string) => void;
}

const signed = (n: number, digits: number) => `${n >= 0 ? '+' : '−'}${Math.abs(n).toFixed(digits)}`;

/** `pip_diff` is blue minus ivory, and fewer pips means ahead. */
const raceLabel = (pipDiff: number) =>
  pipDiff === 0 ? 'even' : `${pipDiff < 0 ? 'Blue' : 'Ivory'} leads by ${Math.abs(pipDiff)}`;

/** The reference side of the review: the position, the board and what the engine thinks of each play. */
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
  onCopyXgid,
}) => {
  const pos = item.position;
  const cand = pos.candidates[selectedCandIdx] || pos.candidates[0];
  const board = boardView === 'after' && cand?.resulting_board ? cand.resulting_board : pos.board;

  return (
    <section
      aria-label="Position"
      className="lg:col-span-5 lg:sticky lg:top-[4.5rem] lg:max-h-[calc(100vh-5.5rem)] lg:overflow-y-auto [scrollbar-width:thin] space-y-3"
    >
      <Card>
        <div className="px-4 pt-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold">
              Roll {pos.dice}, best play <span className="font-mono">{item.target_move}</span>
            </h2>
            <p className="text-muted">
              {scoreLabel(pos)} · Cube {pos.cube_value} · <span title="Dataset split of this position">{item.dataset_split} split</span>
            </p>
          </div>
          <Button variant="ghost" size="sm" onClick={() => onCopyXgid(pos.xgid)}>
            Copy XGID
          </Button>
        </div>

        <div className="p-3 space-y-2">
          <div className="px-1 flex flex-wrap items-center justify-between gap-2">
            <SegmentedControl
              label="Board"
              value={boardView}
              onChange={onBoardView}
              options={[
                { value: 'before', label: 'Before', title: 'Position before the move (B)' },
                { value: 'after', label: 'After', title: 'Position after the selected play (A)' },
              ]}
            />
            <div className="flex items-center gap-3">
              <Checkbox checked={showArrows} onChange={e => onShowArrows(e.target.checked)} title="Shortcut: V">
                Arrows
              </Checkbox>
              <Button variant="ghost" size="sm" onClick={onToggleHome} title="Shortcut: O">
                Flip board
              </Button>
            </div>
          </div>
          <BackgammonBoardSVG
            board={board}
            dice={pos.dice}
            cubeValue={pos.cube_value}
            homeRight={homeRight}
            showArrows={showArrows}
            isAfterView={boardView === 'after'}
            arrows={cand?.steps || []}
            hoverInspect={hoverInspect}
          />
          <p aria-live="polite" className="px-1 min-h-5">
            <BoardStatus inspect={hoverInspect} points={board.points} />
          </p>
          <dl className="px-1 flex flex-wrap gap-x-5 gap-y-1">
            <PipStat label="Blue (to move)" value={`${board.you_pips} pips`} />
            <PipStat label="Ivory" value={`${board.opp_pips} pips`} />
            <PipStat label="Race" value={raceLabel(board.pip_diff)} />
          </dl>
        </div>
      </Card>

      {pos.candidates.length > 0 && (
        <Card as="section" className="overflow-hidden">
          <div className="px-4 py-2.5 flex flex-wrap items-baseline justify-between gap-x-3">
            <h2 className="text-sm font-semibold">Engine’s candidate plays</h2>
            <span className="text-muted">Click one to see it on the board</span>
          </div>
          <table className="w-full text-left border-collapse tabular-nums">
            <thead>
              <tr className="border-y border-line text-muted">
                <th className="py-1.5 pl-4 pr-2 font-medium">Play</th>
                <th className="py-1.5 px-2 font-medium text-right">Equity</th>
                <th className="py-1.5 px-2 font-medium text-right">Loss</th>
                <th className="py-1.5 pl-2 pr-4 font-medium text-right" title="Win / gammon / backgammon chances in percent">
                  W / G / BG %
                </th>
              </tr>
            </thead>
            <tbody>
              {pos.candidates.map((c, idx) => {
                const on = idx === selectedCandIdx;
                return (
                  <tr key={idx} onClick={() => onSelectCandidate(idx)} className={cx('cursor-pointer', on ? 'bg-accent-tint' : 'hover:bg-raised')}>
                    <td className="py-1.5 pl-4 pr-2">
                      <button type="button" aria-pressed={on} className="font-mono text-left">
                        {c.rank}. {c.move}
                      </button>
                    </td>
                    <td className="py-1.5 px-2 text-right">{c.equity !== null ? signed(c.equity, 3) : '—'}</td>
                    <td className="py-1.5 px-2 text-right text-soft">{c.diff ? Math.abs(c.diff).toFixed(3) : '—'}</td>
                    <td className="py-1.5 pl-2 pr-4 text-right text-soft">
                      {c.win_pct !== null ? `${c.win_pct} / ${c.gammon_pct} / ${c.bg_pct}` : '—'}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Card>
      )}
    </section>
  );
};

/** What the hovered move or point in the response means on this board. */
const BoardStatus: React.FC<{ inspect: HoverInspect | null; points: number[] }> = ({ inspect, points }) => {
  if (!inspect) return <span className="text-muted">Hover a move or point in the response to check it here.</span>;
  if (inspect.type === 'illegal') {
    return (
      <span className="text-fail-ink font-semibold">
        Illegal move {inspect.label}: {inspect.reason}
      </span>
    );
  }
  if (inspect.type === 'move') return <span className="text-accent-ink">{inspect.reason}</span>;
  const n = points[inspect.point ?? 0] ?? 0;
  const count = `${Math.abs(n)} ${n > 0 ? 'blue' : 'ivory'} checker${Math.abs(n) === 1 ? '' : 's'}`;
  return (
    <span className="text-accent-ink">
      {inspect.label}: {n === 0 ? 'empty' : count}
    </span>
  );
};

const PipStat: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <div className="flex gap-1.5">
    <dt className="text-muted">{label}</dt>
    <dd className="font-medium tabular-nums">{value}</dd>
  </div>
);
