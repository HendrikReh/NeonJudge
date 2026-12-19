import type { BoardDict, HoverInspect } from '../../types';

export interface ParsedSegment {
  kind: 'text' | 'token';
  text: string;
  inspect?: HoverInspect;
}

function parsePt(raw: string): number | null {
  const s = raw.toLowerCase().replace('*', '');
  if (s === 'bar') return 25;
  if (s === 'off') return 0;
  const n = Number(s);
  return Number.isInteger(n) && n >= 0 && n <= 25 ? n : null;
}

export function validateStepLocally(
  board: BoardDict,
  fromPt: number,
  toPt: number,
  diceStr: string,
  allowPostBarSecondDie = false
): HoverInspect {
  const pts = board.points;
  const label = `${fromPt === 25 ? 'bar' : fromPt}/${toPt === 0 ? 'off' : toPt}`;

  if (toPt >= fromPt) {
    return { type: 'illegal', from: fromPt, to: toPt, label, reason: `Backwards move (${label})` };
  }
  if (board.you_bar > 0 && fromPt !== 25 && !(allowPostBarSecondDie && board.you_bar === 1)) {
    return { type: 'illegal', from: fromPt, to: toPt, label, reason: 'Must enter from bar first' };
  }
  if ((pts[fromPt] || 0) <= 0) {
    return {
      type: 'illegal',
      from: fromPt,
      to: toPt,
      label,
      reason: `Ghost checker: 0 checkers on ${fromPt === 25 ? 'bar' : `${fromPt}-point`}`,
    };
  }
  if (toPt >= 1 && (pts[toPt] || 0) <= -2) {
    return {
      type: 'illegal',
      from: fromPt,
      to: toPt,
      label,
      reason: `Blocked: Opponent owns the ${toPt}-point (${Math.abs(pts[toPt])} checkers)`,
    };
  }
  const dParts = diceStr.split('-').map(Number).filter(n => n >= 1 && n <= 6);
  if (dParts.length === 2) {
    const [d1, d2] = dParts;
    const dist = fromPt - toPt;
    const validDists = d1 === d2 ? new Set([d1, d1 * 2, d1 * 3, d1 * 4]) : new Set([d1, d2, d1 + d2]);
    if (toPt > 0 && !validDists.has(dist)) {
      return {
        type: 'illegal',
        from: fromPt,
        to: toPt,
        label,
        reason: `Distance ${dist} impossible for roll ${diceStr}`,
      };
    }
  }
  const hit = toPt >= 1 && pts[toPt] === -1;
  return {
    type: 'move',
    from: fromPt,
    to: toPt,
    hit,
    label,
    reason: `Legal move ${label}${hit ? '* (hits blot)' : ''}`,
  };
}

/**
 * Splits LLM explanation prose into plain text and interactive backgammon tokens
 * (`8/5*`, `24/21`, `bar/22`, `5-point`, `bar point`, `midpoint`) for live board cross-highlighting.
 */
export function tokenizeBackgammonProse(text: string, board: BoardDict, diceStr: string): ParsedSegment[] {
  const rx = /\b((?:bar|off|\d{1,2})\*?(?:\/(?:bar|off|\d{1,2})\*?)+|\d{1,2}-(?:point|pt)|bar[- ]point|mid[- ]?point)\b/gi;
  const hasBarEntry = /\b(?:bar|25)\/(?:19|20|21|22|23|24)\*?\b/i.test(text);
  const out: ParsedSegment[] = [];
  let last = 0;

  for (const m of text.matchAll(rx)) {
    const idx = m.index ?? 0;
    const raw = m[0];
    if (idx > last) out.push({ kind: 'text', text: text.slice(last, idx) });

    if (raw.includes('/')) {
      const parts = raw.split('/');
      if (parts.length >= 3) {
        // Skip slash-separated point lists like 4/6/8/11/13 or 21/19/17/15
        out.push({ kind: 'text', text: raw });
      } else {
        const a = parsePt(parts[0]);
        const b = parsePt(parts[1]);
        // Skip obvious probability fractions like 15/36 or 4/36
        if (a === null || b === null || a > 25 || b > 25 || (a < b && [2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 36].includes(b))) {
          out.push({ kind: 'text', text: raw });
        } else {
          out.push({ kind: 'token', text: raw, inspect: validateStepLocally(board, a, b, diceStr, hasBarEntry) });
        }
      }
    } else if (/mid[- ]?point/i.test(raw)) {
      out.push({ kind: 'token', text: raw, inspect: { type: 'point', point: 13, label: raw } });
    } else if (/bar[- ]point/i.test(raw)) {
      out.push({ kind: 'token', text: raw, inspect: { type: 'point', point: 7, label: raw } });
    } else {
      const pt = Number(raw.match(/\d{1,2}/)?.[0] || 0);
      if (pt >= 1 && pt <= 24) {
        out.push({ kind: 'token', text: raw, inspect: { type: 'point', point: pt, label: raw } });
      } else {
        out.push({ kind: 'text', text: raw });
      }
    }
    last = idx + raw.length;
  }

  if (last < text.length) out.push({ kind: 'text', text: text.slice(last) });
  return out;
}
