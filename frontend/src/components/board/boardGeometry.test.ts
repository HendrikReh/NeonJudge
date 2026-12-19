import { describe, expect, it } from 'vitest';
import { BAR_WIDTH, BOARD_FRAME, POINT_WIDTH, hoverHighlights, pointSlot } from './boardGeometry';

describe('pointSlot', () => {
  it('puts the home board bottom right when homeRight', () => {
    expect(pointSlot(1, true)).toMatchObject({ isTop: false, x: BOARD_FRAME + 11 * POINT_WIDTH + BAR_WIDTH });
    expect(pointSlot(12, true)).toMatchObject({ isTop: false, x: BOARD_FRAME });
    expect(pointSlot(13, true)).toMatchObject({ isTop: true, x: BOARD_FRAME });
    expect(pointSlot(24, true)).toMatchObject({ isTop: true, x: BOARD_FRAME + 11 * POINT_WIDTH + BAR_WIDTH });
  });

  it('mirrors left-to-right when the home board is on the left', () => {
    expect(pointSlot(1, false).x).toBe(BOARD_FRAME);
    expect(pointSlot(24, false).x).toBe(BOARD_FRAME);
    expect(pointSlot(6, false).x).toBe(BOARD_FRAME + 5 * POINT_WIDTH);
    expect(pointSlot(7, false).x).toBe(BOARD_FRAME + 6 * POINT_WIDTH + BAR_WIDTH);
  });

  it('places every point in its own column per row', () => {
    for (const homeRight of [true, false]) {
      const xs = (pts: number[]) => new Set(pts.map(p => pointSlot(p, homeRight).x)).size;
      expect(xs([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12])).toBe(12);
      expect(xs([13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24])).toBe(12);
      expect(pointSlot(5, homeRight).cx).toBe(pointSlot(5, homeRight).x + POINT_WIDTH / 2);
    }
  });
});

describe('hoverHighlights', () => {
  it('highlights nothing without a hover', () => {
    const h = hoverHighlights(null);
    expect([...h.highlightPts]).toEqual([]);
    expect(h.illegalPt).toBeNull();
  });

  it('highlights a referenced point and both ends of a legal move', () => {
    expect([...hoverHighlights({ type: 'point', point: 5 }).highlightPts]).toEqual([5]);
    expect([...hoverHighlights({ type: 'move', from: 8, to: 5 }).highlightPts].sort()).toEqual([5, 8]);
  });

  it('marks the destination of an illegal move, or its origin for bear-off', () => {
    expect(hoverHighlights({ type: 'illegal', from: 24, to: 21 })).toMatchObject({ illegalPt: 21 });
    expect(hoverHighlights({ type: 'illegal', from: 6, to: 0 })).toMatchObject({ illegalPt: 6 });
    expect(hoverHighlights({ type: 'illegal', from: 25, to: 0 }).illegalPt).toBeNull();
  });
});
