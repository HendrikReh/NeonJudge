import { describe, expect, it } from 'vitest';
import type { MoveSpan } from '../../types';
import { tokenizeBackgammonProse } from '../board/moveTokenParser';
import { parseMarkdownBlocks, parseMarkdownInline, sliceMoveSpans, type InlineNode } from './markdownParser';

function spanFor(full: string, token: string, type: 'move' | 'illegal' = 'move'): MoveSpan {
  const start = full.indexOf(token);
  if (start < 0) throw new Error(`Token ${token} not found in text`);
  return {
    start,
    end: start + token.length,
    type,
    from: 8,
    to: 5,
    hit: token.includes('*'),
    label: token,
    reason: type === 'illegal' ? 'Illegal test move' : 'Legal test move',
  };
}

function collectLeafTokens(nodes: InlineNode[], spans: MoveSpan[]): Array<{ text: string; type?: string }> {
  const out: Array<{ text: string; type?: string }> = [];
  for (const n of nodes) {
    if (n.kind === 'text' || n.kind === 'code') {
      const local = sliceMoveSpans(spans, n.offset, n.text.length);
      for (const seg of tokenizeBackgammonProse(n.text, local)) {
        if (seg.kind === 'token') out.push({ text: seg.text, type: seg.inspect?.type });
      }
    } else {
      out.push(...collectLeafTokens(n.children, spans));
    }
  }
  return out;
}

describe('parseMarkdownBlocks', () => {
  it('parses headings, paragraphs, hr, lists, blockquotes, fenced code, and tables with exact offsets', () => {
    const md = [
      '## Key Idea',
      '',
      'Play **8/5* 7/5** to make the 5-point.',
      '',
      '---',
      '',
      '- Bullet one with `13/7`',
      '- Bullet two',
      '',
      '1. First step',
      '2. Second step',
      '',
      '> Remember: lower pip count is ahead.',
      '',
      '| Move | Equity |',
      '| :--- | ---: |',
      '| 8/5* 7/5 | +0.512 |',
      '| 13/11 8/5* | +0.464 |',
      '',
      '```',
      'MOVE: 8/5* 7/5',
      '```',
    ].join('\n');

    const blocks = parseMarkdownBlocks(md);
    expect(blocks.map(b => b.kind)).toEqual([
      'heading',
      'paragraph',
      'hr',
      'ul',
      'ol',
      'blockquote',
      'table',
      'code',
    ]);

    // Every TextSlice offset must match the exact substring in the original string
    const heading = blocks[0];
    if (heading.kind === 'heading') {
      expect(heading.level).toBe(2);
      expect(md.slice(heading.content.offset, heading.content.offset + heading.content.text.length)).toBe('Key Idea');
    }

    const table = blocks[6];
    if (table.kind === 'table') {
      expect(table.headers.map(h => h.text)).toEqual(['Move', 'Equity']);
      expect(table.rows).toHaveLength(2);
      const cell0 = table.rows[0][0];
      expect(md.slice(cell0.offset, cell0.offset + cell0.text.length)).toBe('8/5* 7/5');
    }
  });
});

describe('parseMarkdownInline & move_spans offset preservation', () => {
  it('preserves backgammon hit markers (8/5* and 6/2*) without eating them as italic', () => {
    const text = 'Play 8/5* and avoid 6/2* because *timing* matters.';
    const spans = [spanFor(text, '8/5*'), spanFor(text, '6/2*', 'illegal')];
    const nodes = parseMarkdownInline(text, 0, spans);

    // Only `*timing*` should become an `em` node; `8/5*` and `6/2*` stay intact
    const ems = nodes.filter(n => n.kind === 'em');
    expect(ems).toHaveLength(1);
    const tokens = collectLeafTokens(nodes, spans);
    expect(tokens).toEqual([
      { text: '8/5*', type: 'move' },
      { text: '6/2*', type: 'illegal' },
    ]);
  });

  it('preserves exact move_spans inside **bold**, `inline code`, and headings', () => {
    const full = '## Why **8/5* 7/5** beats `24/21` on the 5-point';
    const spans = [
      spanFor(full, '8/5*', 'move'),
      spanFor(full, '7/5', 'move'),
      spanFor(full, '24/21', 'illegal'),
    ];
    const [heading] = parseMarkdownBlocks(full);
    expect(heading.kind).toBe('heading');
    if (heading.kind === 'heading') {
      const inline = parseMarkdownInline(heading.content.text, heading.content.offset, spans);
      expect(inline.some(n => n.kind === 'strong')).toBe(true);
      expect(inline.some(n => n.kind === 'code')).toBe(true);
      const tokens = collectLeafTokens(inline, spans);
      expect(tokens).toEqual([
        { text: '8/5*', type: 'move' },
        { text: '7/5', type: 'move' },
        { text: '24/21', type: 'illegal' },
        { text: '5-point', type: 'point' },
      ]);
    }
  });
});
