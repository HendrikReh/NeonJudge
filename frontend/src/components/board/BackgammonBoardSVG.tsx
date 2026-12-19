import React from 'react';
import type { BoardDict, HoverInspect, MoveStep } from '../../types';

interface Props {
  board: BoardDict;
  dice: string;
  cubeValue: number;
  homeRight: boolean;
  showArrows: boolean;
  isAfterView: boolean;
  arrows: MoveStep[];
  hoverInspect: HoverInspect | null;
}

export const BackgammonBoardSVG: React.FC<Props> = ({
  board,
  dice,
  cubeValue,
  homeRight,
  showArrows,
  isAfterView,
  arrows,
  hoverInspect,
}) => {
  const W = 640;
  const H = 430;
  const frame = 20;
  const innerTop = 30;
  const innerBottom = 400;
  const triH = 152;
  const barX = 20 + 6 * 45;
  const barW = 44;

  const getSlot = (pt: number) => {
    const isTop = pt >= 13;
    const colIndex = homeRight ? (isTop ? pt - 13 : 12 - pt) : isTop ? 24 - pt : pt - 1;
    const x = frame + colIndex * 45 + (colIndex >= 6 ? barW : 0);
    return { pt, isTop, x, cx: x + 22.5 };
  };

  const highlightPts = new Set<number>();
  let illegalPt: number | null = null;
  if (hoverInspect) {
    if (hoverInspect.type === 'point' && hoverInspect.point) highlightPts.add(hoverInspect.point);
    if (hoverInspect.type === 'move') {
      if (hoverInspect.from) highlightPts.add(hoverInspect.from);
      if (hoverInspect.to) highlightPts.add(hoverInspect.to);
    }
    if (hoverInspect.type === 'illegal') {
      if (hoverInspect.from) highlightPts.add(hoverInspect.from);
      if (hoverInspect.to && hoverInspect.to >= 1 && hoverInspect.to <= 24) illegalPt = hoverInspect.to;
      else if (hoverInspect.from && hoverInspect.from >= 1 && hoverInspect.from <= 24) illegalPt = hoverInspect.from;
    }
  }

  const diceNums = dice
    .split('-')
    .map(Number)
    .filter(n => n >= 1 && n <= 6);
  const diceBaseX = homeRight ? 430 : 118;

  const diePips = (v: number): Array<[number, number]> => {
    const map: Record<number, Array<[number, number]>> = {
      1: [[16, 16]],
      2: [[9, 9], [23, 23]],
      3: [[9, 9], [16, 16], [23, 23]],
      4: [[9, 9], [23, 9], [9, 23], [23, 23]],
      5: [[9, 9], [23, 9], [16, 16], [9, 23], [23, 23]],
      6: [[9, 8], [23, 8], [9, 16], [23, 16], [9, 24], [23, 24]],
    };
    return map[v] || [[16, 16]];
  };

  const renderArrow = (
    fromPt: number,
    toPt: number,
    badge: string | null,
    opts: { hit?: boolean; highlight?: boolean; illegal?: boolean },
    key: string
  ) => {
    const x1 = fromPt === 25 ? barX + barW / 2 : getSlot(fromPt).cx;
    const t1 = fromPt === 25 ? false : fromPt >= 13;
    const y1 = fromPt === 25 ? 280 : t1 ? innerTop + 62 : innerBottom - 62;

    const x2 = toPt === 0 ? (homeRight ? 624 : 16) : getSlot(toPt).cx;
    const t2 = toPt === 0 ? false : toPt >= 13;
    const y2 = toPt === 0 ? innerBottom - 60 : t2 ? innerTop + 74 : innerBottom - 74;

    const midX = (x1 + x2) / 2;
    const arch = t1 === t2 ? (t1 ? 54 : -54) : 0;
    const midY = (y1 + y2) / 2 + arch;

    const color = opts.illegal ? '#ef4444' : opts.highlight ? '#fbbf24' : '#38bdf8';
    const marker = opts.illegal ? 'url(#ahRed)' : opts.highlight ? 'url(#ahAmber)' : 'url(#ahBlue)';
    const bx = (x1 + 2 * midX + x2) / 4;
    const by = (y1 + 2 * midY + y2) / 4;

    return (
      <g key={key}>
        <path
          d={`M ${x1} ${y1} Q ${midX} ${midY} ${x2} ${y2}`}
          fill="none"
          stroke={color}
          strokeWidth={opts.highlight || opts.illegal ? 3.5 : 2.8}
          strokeDasharray={opts.illegal ? '6 4' : undefined}
          markerEnd={marker}
          opacity={0.95}
        />
        {badge && (
          <>
            <circle cx={bx} cy={by} r={11} fill="#0f172a" stroke={color} strokeWidth={1.8} />
            <text x={bx} y={by + 4} textAnchor="middle" fill="#ffffff" fontSize={12} fontWeight={700}>
              {badge}
            </text>
          </>
        )}
        {opts.hit && toPt >= 1 && (
          <>
            <circle cx={x2} cy={y2 - (t2 ? -14 : 14)} r={10} fill="#dc2626" stroke="#fecaca" strokeWidth={1.5} />
            <text x={x2} y={y2 - (t2 ? -18 : 10)} textAnchor="middle" fill="#ffffff" fontSize={13} fontWeight={800}>
              *
            </text>
          </>
        )}
      </g>
    );
  };

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto rounded-lg select-none" role="img" aria-label="Backgammon Board">
      <defs>
        <marker id="ahBlue" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto">
          <path d="M0,1 L7,4 L0,7 Z" fill="#38bdf8" />
        </marker>
        <marker id="ahAmber" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto">
          <path d="M0,1 L7,4 L0,7 Z" fill="#fbbf24" />
        </marker>
        <marker id="ahRed" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto">
          <path d="M0,1 L7,4 L0,7 Z" fill="#ef4444" />
        </marker>
      </defs>

      <rect x={0} y={0} width={W} height={H} rx={10} fill="#161c27" stroke="#334155" strokeWidth={2} />
      <rect x={frame} y={innerTop} width={270} height={innerBottom - innerTop} fill="#24332b" />
      <rect x={barX + barW} y={innerTop} width={270} height={innerBottom - innerTop} fill="#24332b" />
      <rect x={barX} y={innerTop} width={barW} height={innerBottom - innerTop} fill="#111620" stroke="#334155" />
      <text x={barX + barW / 2} y={219} textAnchor="middle" fill="#94a3b8" fontSize={12} fontWeight={600}>
        BAR
      </text>

      {Array.from({ length: 24 }, (_, i) => i + 1).map(pt => {
        const s = getSlot(pt);
        let fill = pt % 2 === 1 ? '#5c3b2e' : '#bfa98a';
        let stroke = 'none';
        let sw = 0;
        if (illegalPt === pt) {
          fill = '#b91c1c';
          stroke = '#fca5a5';
          sw = 2.5;
        } else if (highlightPts.has(pt)) {
          fill = '#0284c7';
          stroke = '#7dd3fc';
          sw = 2.5;
        }
        const poly = s.isTop
          ? `${s.x},${innerTop} ${s.x + 45},${innerTop} ${s.cx},${innerTop + triH}`
          : `${s.x},${innerBottom} ${s.x + 45},${innerBottom} ${s.cx},${innerBottom - triH}`;
        return (
          <g key={`pt-${pt}`}>
            <polygon points={poly} fill={fill} stroke={stroke} strokeWidth={sw} className={illegalPt === pt ? 'svg-pulse' : undefined} />
            <text
              x={s.cx}
              y={s.isTop ? 20 : 419}
              textAnchor="middle"
              fill={illegalPt === pt ? '#fca5a5' : highlightPts.has(pt) ? '#7dd3fc' : '#cbd5e1'}
              fontSize={12}
              fontWeight={highlightPts.has(pt) || illegalPt === pt ? 700 : 500}
            >
              {pt}
            </text>
          </g>
        );
      })}

      {/* Checkers on points 1..24 */}
      {Array.from({ length: 24 }, (_, i) => i + 1).map(pt => {
        const val = board.points[pt] || 0;
        if (val === 0) return null;
        const ownerYou = val > 0;
        const n = Math.abs(val);
        const s = getSlot(pt);
        const maxDraw = Math.min(n, 5);
        const step = n >= 5 ? 30 : 33;
        return (
          <g key={`chk-${pt}`}>
            {Array.from({ length: maxDraw }, (_, idx) => {
              const cy = s.isTop ? innerTop + 20.5 + idx * step : innerBottom - 20.5 - idx * step;
              return (
                <g key={idx}>
                  <circle
                    cx={s.cx}
                    cy={cy}
                    r={17.5}
                    fill={ownerYou ? '#1d4ed8' : '#f5efe0'}
                    stroke={ownerYou ? '#93c5fd' : '#9c8b6e'}
                    strokeWidth={2}
                  />
                  <circle
                    cx={s.cx}
                    cy={cy}
                    r={12.5}
                    fill="none"
                    stroke={ownerYou ? '#3b82f6' : '#e2d7be'}
                    strokeWidth={1.1}
                    opacity={0.7}
                  />
                  {idx === maxDraw - 1 && n > 5 && (
                    <text x={s.cx} y={cy + 4} textAnchor="middle" fill={ownerYou ? '#ffffff' : '#0f172a'} fontSize={12} fontWeight={700}>
                      {n}
                    </text>
                  )}
                  {n === 1 && ownerYou && isAfterView && (
                    <circle cx={s.cx} cy={cy} r={20.5} fill="none" stroke="#fbbf24" strokeWidth={1.5} strokeDasharray="4 3" />
                  )}
                </g>
              );
            })}
          </g>
        );
      })}

      {/* Bar checkers */}
      {board.opp_bar > 0 && (
        <g>
          <circle cx={barX + barW / 2} cy={150} r={16} fill="#f5efe0" stroke="#ef4444" strokeWidth={2.5} />
          <text x={barX + barW / 2} y={154} textAnchor="middle" fill="#0f172a" fontSize={12} fontWeight={700}>
            {board.opp_bar}
          </text>
        </g>
      )}
      {board.you_bar > 0 && (
        <g>
          <circle cx={barX + barW / 2} cy={280} r={16} fill="#1d4ed8" stroke="#93c5fd" strokeWidth={2.5} />
          <text x={barX + barW / 2} y={284} textAnchor="middle" fill="#ffffff" fontSize={12} fontWeight={700}>
            {board.you_bar}
          </text>
        </g>
      )}

      {/* Dice */}
      {diceNums.map((d, i) => (
        <g key={`die-${i}`} transform={`translate(${diceBaseX + i * 40}, 200)`}>
          <rect width={32} height={32} rx={6} fill="#1e40af" stroke="#bfdbfe" strokeWidth={1.5} />
          {diePips(d).map(([px, py], pi) => (
            <circle key={pi} cx={px} cy={py} r={3} fill="#ffffff" />
          ))}
        </g>
      ))}

      {/* Doubling cube */}
      <g transform={`translate(${barX + 6}, 248)`}>
        <rect width={32} height={32} rx={5} fill="#f8fafc" stroke="#94a3b8" strokeWidth={1.5} />
        <text x={16} y={21} textAnchor="middle" fill="#0f172a" fontSize={13} fontWeight={800}>
          {cubeValue === 1 ? 64 : cubeValue}
        </text>
      </g>

      {/* Candidate Move Arrows */}
      {showArrows &&
        arrows.map((m, idx) => renderArrow(m.from, m.to, String(idx + 1), { hit: m.hit }, `cand-${idx}`))}

      {/* Cross-Highlight Hover Arrow */}
      {hoverInspect &&
        (hoverInspect.type === 'move' || hoverInspect.type === 'illegal') &&
        hoverInspect.from !== undefined &&
        hoverInspect.to !== undefined &&
        renderArrow(
          hoverInspect.from,
          hoverInspect.to,
          hoverInspect.type === 'illegal' ? '✕' : null,
          { hit: hoverInspect.hit, highlight: hoverInspect.type === 'move', illegal: hoverInspect.type === 'illegal' },
          'hover-arrow'
        )}

      {/* Illegal Move Warning Banner directly on board */}
      {hoverInspect?.type === 'illegal' && (
        <g>
          <rect x={85} y={190} width={470} height={38} rx={8} fill="#7f1d1d" stroke="#fca5a5" strokeWidth={2} />
          <text x={320} y={214} textAnchor="middle" fill="#ffffff" fontSize={12} fontWeight={700}>
            {`ILLEGAL MOVE (${hoverInspect.label}): ${hoverInspect.reason || 'Violates rules'}`}
          </text>
        </g>
      )}
    </svg>
  );
};
