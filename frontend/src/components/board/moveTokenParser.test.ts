import { describe, expect, it } from 'vitest';
import fixture from './__fixtures__/moveSpans.json';
import type { MoveSpan } from '../../types';
import { tokenizeBackgammonProse, type ParsedSegment } from './moveTokenParser';

// Cases are real backend `hover_spans` output (backend/tests/test_move_spans.py keeps them current).
const cases = fixture as Array<{ name: string; text: string; move_spans: MoveSpan[] }>;
const byName = (name: string) => cases.find(c => c.name === name)!;

const tokens = (segs: ParsedSegment[]) => segs.filter(s => s.kind === 'token');
const tokenTexts = (segs: ParsedSegment[]) => tokens(segs).map(s => s.text);
const verdict = (segs: ParsedSegment[], text: string) => tokens(segs).find(s => s.text === text)?.inspect;

describe('tokenizeBackgammonProse', () => {
  it.each(cases)('round-trips the text for "$name"', ({ text, move_spans }) => {
    const segs = tokenizeBackgammonProse(text, move_spans);
    expect(segs.map(s => s.text).join('')).toBe(text);
  });

  it.each(cases)('shows exactly the backend move verdicts for "$name"', ({ text, move_spans }) => {
    const segs = tokenizeBackgammonProse(text, move_spans);
    const moves = tokens(segs).filter(s => s.inspect?.type !== 'point');
    expect(moves.map(s => [s.text, s.inspect?.type, s.inspect?.reason])).toEqual(
      move_spans.map(sp => [sp.label, sp.type, sp.reason])
    );
  });

  it('leaves fractions and prose point lists as plain text', () => {
    const { text, move_spans } = byName('fractions, point lists and point references');
    const shown = tokenTexts(tokenizeBackgammonProse(text, move_spans));
    expect(shown).not.toContain('15/36');
    expect(shown.some(t => t.startsWith('4/6/8'))).toBe(false);
  });

  it('highlights point references client-side', () => {
    const { text, move_spans } = byName('fractions, point lists and point references');
    const segs = tokenizeBackgammonProse(text, move_spans);
    expect(verdict(segs, '5-point')).toEqual({ type: 'point', point: 5, label: '5-point' });
    expect(verdict(segs, 'midpoint')).toMatchObject({ type: 'point', point: 13 });
    expect(verdict(segs, 'bar point')).toMatchObject({ type: 'point', point: 7 });
  });

  it('marks hits, ghost checkers and blocked points from the backend', () => {
    const { text, move_spans } = byName('fractions, point lists and point references');
    const segs = tokenizeBackgammonProse(text, move_spans);
    expect(verdict(segs, '8/5*')).toMatchObject({ type: 'move', from: 8, to: 5, hit: true });
    expect(verdict(segs, '7/5')).toMatchObject({ type: 'move', hit: false });
    expect(verdict(segs, '9/6')?.reason).toMatch(/No checker/);
    expect(verdict(segs, '24/21')?.reason).toMatch(/Blocked/);
  });

  it('handles bar entry', () => {
    const { text, move_spans } = byName('bar entry');
    const segs = tokenizeBackgammonProse(text, move_spans);
    expect(verdict(segs, 'bar/21')).toMatchObject({ type: 'move', from: 25, to: 21 });
    expect(verdict(segs, 'bar/19')).toMatchObject({ type: 'illegal' });
  });

  it('handles bear-off, legal and illegal', () => {
    const bear = tokenizeBackgammonProse(byName('bear-off').text, byName('bear-off').move_spans);
    expect(verdict(bear, '6/off')).toMatchObject({ type: 'move', from: 6, to: 0 });
    const early = byName('chains and repeats');
    expect(verdict(tokenizeBackgammonProse(early.text, early.move_spans), '6/off')?.reason).toMatch(/Cannot bear off/);
  });

  it('keeps a chained move as one token spanning all its steps', () => {
    const { text, move_spans } = byName('chains and repeats');
    expect(verdict(tokenizeBackgammonProse(text, move_spans), '8/5*/3')).toMatchObject({ type: 'move', from: 8, to: 3 });
  });

  it('ignores spans that do not match the text', () => {
    const stale: MoveSpan = { start: 0, end: 4, type: 'illegal', from: 9, to: 6, hit: false, label: '9/6!', reason: 'x' };
    const segs = tokenizeBackgammonProse('Play 8/5* 7/5', [stale]);
    expect(tokens(segs)).toEqual([]);
    expect(segs.map(s => s.text).join('')).toBe('Play 8/5* 7/5');
  });

  it('works without spans (empty response placeholder)', () => {
    expect(tokenizeBackgammonProse('(Empty response)')).toEqual([{ kind: 'text', text: '(Empty response)' }]);
  });
});
