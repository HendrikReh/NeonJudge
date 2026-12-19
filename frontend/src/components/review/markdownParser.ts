import type { MoveSpan } from '../../types';

export interface TextSlice {
  text: string;
  offset: number; // UTF-16 start offset in the full original response_text
}

export type MarkdownBlock =
  | { kind: 'heading'; level: 1 | 2 | 3 | 4; content: TextSlice }
  | { kind: 'hr' }
  | { kind: 'code'; lang: string; content: TextSlice }
  | { kind: 'blockquote'; lines: TextSlice[] }
  | { kind: 'ul'; items: TextSlice[] }
  | { kind: 'ol'; items: Array<{ num: string; content: TextSlice }> }
  | { kind: 'table'; headers: TextSlice[]; rows: TextSlice[][] }
  | { kind: 'paragraph'; lines: TextSlice[] };

export type InlineNode =
  | { kind: 'text'; text: string; offset: number }
  | { kind: 'strong'; children: InlineNode[] }
  | { kind: 'em'; children: InlineNode[] }
  | { kind: 'code'; text: string; offset: number };

interface LineInfo {
  raw: string;
  start: number;
}

function splitLinesWithOffsets(text: string): LineInfo[] {
  const out: LineInfo[] = [];
  let pos = 0;
  while (pos <= text.length) {
    const nl = text.indexOf('\n', pos);
    if (nl === -1) {
      out.push({ raw: text.slice(pos).replace(/\r$/, ''), start: pos });
      break;
    }
    out.push({ raw: text.slice(pos, nl).replace(/\r$/, ''), start: pos });
    pos = nl + 1;
  }
  return out;
}

function trimmedSlice(line: LineInfo, fromIdx = 0): TextSlice {
  const sub = line.raw.slice(fromIdx);
  const lead = sub.length - sub.trimStart().length;
  const trimmed = sub.trim();
  return { text: trimmed, offset: line.start + fromIdx + lead };
}

const HEADING_RX = /^(#{1,4})\s+(.*)$/;
const HR_RX = /^\s*(?:---+|\*\*\*+|___+)\s*$/;
const FENCE_RX = /^\s*```(\S*)\s*$/;
const UL_RX = /^(\s*[-*+]\s+)(.*)$/;
const OL_RX = /^(\s*(\d+)\.\s+)(.*)$/;
const BQ_RX = /^(\s*>\s?)(.*)$/;
const TABLE_SEP_RX = /^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*$/;

function isTableHeaderPair(lines: LineInfo[], idx: number): boolean {
  if (idx + 1 >= lines.length) return false;
  const header = lines[idx].raw;
  const sep = lines[idx + 1].raw;
  return header.includes('|') && TABLE_SEP_RX.test(sep);
}

function splitTableRow(line: LineInfo): TextSlice[] {
  const raw = line.raw;
  let start = 0;
  let end = raw.length;
  const trimmed = raw.trim();
  const lead = raw.indexOf(trimmed);
  if (lead >= 0) {
    start = lead;
    end = lead + trimmed.length;
  }
  if (raw[start] === '|') start += 1;
  if (end > start && raw[end - 1] === '|') end -= 1;

  const cells: TextSlice[] = [];
  let cellStart = start;
  for (let i = start; i <= end; i++) {
    if (i === end || raw[i] === '|') {
      const seg = raw.slice(cellStart, i);
      const cellLead = seg.length - seg.trimStart().length;
      cells.push({
        text: seg.trim(),
        offset: line.start + cellStart + cellLead,
      });
      cellStart = i + 1;
    }
  }
  return cells;
}

/**
 * Parse LLM response prose into Markdown blocks while preserving exact UTF-16 offsets
 * into the original string so backend `move_spans` align 1:1 with rendered text.
 */
export function parseMarkdownBlocks(text: string): MarkdownBlock[] {
  const lines = splitLinesWithOffsets(text);
  const blocks: MarkdownBlock[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.raw.trim();

    if (!trimmed) {
      i += 1;
      continue;
    }

    // Fenced code block
    const fence = line.raw.match(FENCE_RX);
    if (fence) {
      const lang = fence[1] || '';
      i += 1;
      const startIdx = i;
      while (i < lines.length && !FENCE_RX.test(lines[i].raw)) {
        i += 1;
      }
      const codeLines = lines.slice(startIdx, i);
      const offset = codeLines.length ? codeLines[0].start : line.start;
      const content = codeLines.map(l => l.raw).join('\n');
      blocks.push({ kind: 'code', lang, content: { text: content, offset } });
      if (i < lines.length) i += 1; // skip closing fence
      continue;
    }

    // Horizontal rule
    if (HR_RX.test(line.raw)) {
      blocks.push({ kind: 'hr' });
      i += 1;
      continue;
    }

    // Heading (# .. ####)
    const hm = line.raw.match(HEADING_RX);
    if (hm) {
      const level = Math.min(4, hm[1].length) as 1 | 2 | 3 | 4;
      const prefixLen = line.raw.indexOf(hm[2]);
      blocks.push({ kind: 'heading', level, content: trimmedSlice(line, prefixLen) });
      i += 1;
      continue;
    }

    // Markdown table
    if (isTableHeaderPair(lines, i)) {
      const headers = splitTableRow(lines[i]);
      i += 2; // skip header + separator
      const rows: TextSlice[][] = [];
      while (i < lines.length && lines[i].raw.trim() && lines[i].raw.includes('|')) {
        rows.push(splitTableRow(lines[i]));
        i += 1;
      }
      blocks.push({ kind: 'table', headers, rows });
      continue;
    }

    // Blockquote
    if (BQ_RX.test(line.raw)) {
      const bqLines: TextSlice[] = [];
      while (i < lines.length) {
        const bm = lines[i].raw.match(BQ_RX);
        if (!bm) break;
        bqLines.push(trimmedSlice(lines[i], bm[1].length));
        i += 1;
      }
      blocks.push({ kind: 'blockquote', lines: bqLines });
      continue;
    }

    // Unordered list
    if (UL_RX.test(line.raw)) {
      const items: TextSlice[] = [];
      while (i < lines.length) {
        const um = lines[i].raw.match(UL_RX);
        if (!um) break;
        items.push(trimmedSlice(lines[i], um[1].length));
        i += 1;
      }
      blocks.push({ kind: 'ul', items });
      continue;
    }

    // Ordered list
    if (OL_RX.test(line.raw)) {
      const items: Array<{ num: string; content: TextSlice }> = [];
      while (i < lines.length) {
        const om = lines[i].raw.match(OL_RX);
        if (!om) break;
        items.push({ num: om[2], content: trimmedSlice(lines[i], om[1].length) });
        i += 1;
      }
      blocks.push({ kind: 'ol', items });
      continue;
    }

    // Paragraph: collect contiguous normal lines
    const pLines: TextSlice[] = [];
    while (i < lines.length) {
      const cur = lines[i];
      if (
        !cur.raw.trim() ||
        HR_RX.test(cur.raw) ||
        HEADING_RX.test(cur.raw) ||
        FENCE_RX.test(cur.raw) ||
        UL_RX.test(cur.raw) ||
        OL_RX.test(cur.raw) ||
        BQ_RX.test(cur.raw) ||
        isTableHeaderPair(lines, i)
      ) {
        break;
      }
      pLines.push(trimmedSlice(cur, 0));
      i += 1;
    }
    if (pLines.length) {
      blocks.push({ kind: 'paragraph', lines: pLines });
    }
  }

  return blocks;
}

function isProtectedStar(text: string, idx: number, baseOffset: number, moveSpans: MoveSpan[]): boolean {
  const abs = baseOffset + idx;
  for (const sp of moveSpans) {
    if (abs >= sp.start && abs < sp.end) return true;
  }
  // Also protect backgammon hit markers like `8/5*` even when no span covers them
  if (idx > 0 && /\d/.test(text[idx - 1]) && text[idx + 1] !== '*') {
    return true;
  }
  return false;
}

/**
 * Parse inline markdown (`code`, **bold**, *italic*) while preserving exact UTF-16 source
 * offsets and never eating backgammon hit markers (`8/5*`, `6/2*`) as italic delimiters.
 */
export function parseMarkdownInline(
  text: string,
  baseOffset: number,
  moveSpans: MoveSpan[] = []
): InlineNode[] {
  const nodes: InlineNode[] = [];
  let bufStart = 0;
  let i = 0;

  const flushText = (endIdx: number) => {
    if (endIdx > bufStart) {
      nodes.push({ kind: 'text', text: text.slice(bufStart, endIdx), offset: baseOffset + bufStart });
    }
  };

  while (i < text.length) {
    const ch = text[i];

    // 1. Inline code: `...`
    if (ch === '`') {
      const close = text.indexOf('`', i + 1);
      if (close > i + 1) {
        flushText(i);
        nodes.push({
          kind: 'code',
          text: text.slice(i + 1, close),
          offset: baseOffset + i + 1,
        });
        i = close + 1;
        bufStart = i;
        continue;
      }
    }

    // 2. Bold: **...**
    if (ch === '*' && text[i + 1] === '*' && i + 2 < text.length && !/\s/.test(text[i + 2])) {
      // Find matching closing ** (skipping empty matches)
      let close = text.indexOf('**', i + 2);
      while (close !== -1 && /\s/.test(text[close - 1])) {
        close = text.indexOf('**', close + 2);
      }
      if (close > i + 2) {
        flushText(i);
        const inner = text.slice(i + 2, close);
        nodes.push({
          kind: 'strong',
          children: parseMarkdownInline(inner, baseOffset + i + 2, moveSpans),
        });
        i = close + 2;
        bufStart = i;
        continue;
      }
    }

    // 3. Italic: *...* (skip single * inside move spans or hit markers like 8/5*)
    if (
      ch === '*' &&
      text[i + 1] !== '*' &&
      !isProtectedStar(text, i, baseOffset, moveSpans) &&
      i + 1 < text.length &&
      !/\s/.test(text[i + 1])
    ) {
      let close = -1;
      for (let j = i + 1; j < text.length; j++) {
        if (text[j] === '*' && text[j + 1] !== '*' && text[j - 1] !== '*') {
          if (!/\s/.test(text[j - 1]) && !isProtectedStar(text, j, baseOffset, moveSpans)) {
            close = j;
            break;
          }
        }
      }
      if (close > i + 1) {
        flushText(i);
        const inner = text.slice(i + 1, close);
        nodes.push({
          kind: 'em',
          children: parseMarkdownInline(inner, baseOffset + i + 1, moveSpans),
        });
        i = close + 1;
        bufStart = i;
        continue;
      }
    }

    i += 1;
  }

  flushText(text.length);
  return nodes;
}

/**
 * Rebase backend `move_spans` falling inside `[sliceOffset, sliceOffset + sliceLen]`
 * to 0-based coordinates relative to the leaf text slice.
 */
export function sliceMoveSpans(moveSpans: MoveSpan[], sliceOffset: number, sliceLen: number): MoveSpan[] {
  if (!moveSpans.length || sliceLen <= 0) return [];
  const sliceEnd = sliceOffset + sliceLen;
  const out: MoveSpan[] = [];
  for (const sp of moveSpans) {
    if (sp.start >= sliceOffset && sp.end <= sliceEnd) {
      out.push({
        ...sp,
        start: sp.start - sliceOffset,
        end: sp.end - sliceOffset,
      });
    }
  }
  return out;
}
