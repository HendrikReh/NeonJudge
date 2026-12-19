import type { HoverInspect, MoveSpan } from '../../types';

export interface ParsedSegment {
  kind: 'text' | 'token';
  text: string;
  inspect?: HoverInspect;
}

// Point references stay client-side: they carry no legality verdict, only a point to highlight.
const POINT_REF_RX = /\b(\d{1,2}-(?:point|pt)|bar[- ]point|mid[- ]?point)\b/gi;

function pointRefInspect(raw: string): HoverInspect | null {
  if (/mid[- ]?point/i.test(raw)) return { type: 'point', point: 13, label: raw };
  if (/bar[- ]point/i.test(raw)) return { type: 'point', point: 7, label: raw };
  const pt = Number(raw.match(/\d{1,2}/)?.[0] || 0);
  return pt >= 1 && pt <= 24 ? { type: 'point', point: pt, label: raw } : null;
}

function pushPointRefs(out: ParsedSegment[], text: string): void {
  let last = 0;
  for (const m of text.matchAll(POINT_REF_RX)) {
    const idx = m.index ?? 0;
    const inspect = pointRefInspect(m[0]);
    if (!inspect) continue;
    if (idx > last) out.push({ kind: 'text', text: text.slice(last, idx) });
    out.push({ kind: 'token', text: m[0], inspect });
    last = idx + m[0].length;
  }
  if (last < text.length) out.push({ kind: 'text', text: text.slice(last) });
}

/**
 * Splits LLM explanation prose into plain text and interactive backgammon tokens for live board
 * cross-highlighting. Move tokens (`8/5*`, `bar/22`, `13/7(2)`) and their legality verdicts come from
 * the backend (`move_spans`, produced by the same classifier as the deterministic code checks), so
 * hover verdicts always equal code-check verdicts. Point references (`5-point`, `bar point`,
 * `midpoint`) are recognised here.
 */
export function tokenizeBackgammonProse(text: string, moveSpans: MoveSpan[] = []): ParsedSegment[] {
  const out: ParsedSegment[] = [];
  let last = 0;
  const spans = [...moveSpans].sort((a, b) => a.start - b.start);
  for (const span of spans) {
    // Ignore spans that overlap a previous one or no longer match the text.
    if (span.start < last || span.end > text.length || text.slice(span.start, span.end) !== span.label) continue;
    pushPointRefs(out, text.slice(last, span.start));
    const { start: _start, end: _end, ...inspect } = span;
    out.push({ kind: 'token', text: span.label, inspect });
    last = span.end;
  }
  pushPointRefs(out, text.slice(last));
  return out.filter(seg => seg.text.length > 0);
}
