import type { HoverInspect } from '../../types';

export const POINT_WIDTH = 45;
export const BOARD_FRAME = 20;
export const BAR_WIDTH = 44;

export interface PointSlot {
  pt: number;
  isTop: boolean;
  x: number;
  cx: number;
}

/**
 * Screen slot of point 1..24 (player-on-roll numbering). Points 13-24 run along the top,
 * 1-12 along the bottom; `homeRight` puts the player's home board (1-6) bottom right.
 */
export function pointSlot(pt: number, homeRight: boolean): PointSlot {
  const isTop = pt >= 13;
  const colIndex = homeRight ? (isTop ? pt - 13 : 12 - pt) : isTop ? 24 - pt : pt - 1;
  const x = BOARD_FRAME + colIndex * POINT_WIDTH + (colIndex >= 6 ? BAR_WIDTH : 0);
  return { pt, isTop, x, cx: x + POINT_WIDTH / 2 };
}

export interface HoverHighlights {
  highlightPts: Set<number>;
  illegalPt: number | null;
}

/** Points to highlight for a hovered token; an illegal move marks its destination (or origin) red. */
export function hoverHighlights(hover: HoverInspect | null): HoverHighlights {
  const highlightPts = new Set<number>();
  let illegalPt: number | null = null;
  if (!hover) return { highlightPts, illegalPt };
  if (hover.type === 'point' && hover.point) highlightPts.add(hover.point);
  if (hover.type === 'move') {
    if (hover.from) highlightPts.add(hover.from);
    if (hover.to) highlightPts.add(hover.to);
  }
  if (hover.type === 'illegal') {
    if (hover.from) highlightPts.add(hover.from);
    if (hover.to && hover.to >= 1 && hover.to <= 24) illegalPt = hover.to;
    else if (hover.from && hover.from >= 1 && hover.from <= 24) illegalPt = hover.from;
  }
  return { highlightPts, illegalPt };
}
