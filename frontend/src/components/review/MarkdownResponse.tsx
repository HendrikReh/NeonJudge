import React, { useMemo } from 'react';
import type { HoverInspect, MoveSpan } from '../../types';
import { tokenizeBackgammonProse } from '../board/moveTokenParser';
import {
  parseMarkdownBlocks,
  parseMarkdownInline,
  sliceMoveSpans,
  type InlineNode,
  type TextSlice,
} from './markdownParser';

interface Props {
  text: string;
  moveSpans: MoveSpan[];
  onHover: (inspect: HoverInspect | null) => void;
}

function renderTokenizedLeaf(
  text: string,
  offset: number,
  moveSpans: MoveSpan[],
  onHover: (inspect: HoverInspect | null) => void,
  keyPrefix: string
): React.ReactNode {
  const localSpans = sliceMoveSpans(moveSpans, offset, text.length);
  const segments = tokenizeBackgammonProse(text, localSpans);
  return segments.map((seg, idx) =>
    seg.kind === 'token' && seg.inspect ? (
      <span
        key={`${keyPrefix}-${idx}`}
        onMouseEnter={() => onHover(seg.inspect!)}
        onMouseLeave={() => onHover(null)}
        className={`bg-token-chip ${seg.inspect.type === 'illegal' ? 'illegal' : ''}`}
      >
        {seg.text}
      </span>
    ) : (
      <React.Fragment key={`${keyPrefix}-${idx}`}>{seg.text}</React.Fragment>
    )
  );
}

function renderInlineNodes(
  nodes: InlineNode[],
  moveSpans: MoveSpan[],
  onHover: (inspect: HoverInspect | null) => void,
  keyPrefix: string
): React.ReactNode {
  return nodes.map((node, idx) => {
    const k = `${keyPrefix}-${idx}`;
    if (node.kind === 'text') {
      return (
        <React.Fragment key={k}>
          {renderTokenizedLeaf(node.text, node.offset, moveSpans, onHover, k)}
        </React.Fragment>
      );
    }
    if (node.kind === 'code') {
      return (
        <code
          key={k}
          className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 font-mono text-[0.85em] text-sky-200"
        >
          {renderTokenizedLeaf(node.text, node.offset, moveSpans, onHover, k)}
        </code>
      );
    }
    if (node.kind === 'strong') {
      return (
        <strong key={k} className="font-semibold text-slate-100">
          {renderInlineNodes(node.children, moveSpans, onHover, k)}
        </strong>
      );
    }
    return (
      <em key={k} className="italic text-slate-200">
        {renderInlineNodes(node.children, moveSpans, onHover, k)}
      </em>
    );
  });
}

function renderSlice(
  slice: TextSlice,
  moveSpans: MoveSpan[],
  onHover: (inspect: HoverInspect | null) => void,
  keyPrefix: string
): React.ReactNode {
  const inline = parseMarkdownInline(slice.text, slice.offset, moveSpans);
  return renderInlineNodes(inline, moveSpans, onHover, keyPrefix);
}

const HEADING_CLASSES: Record<1 | 2 | 3 | 4, string> = {
  1: 'text-base font-bold text-slate-50 pt-1',
  2: 'text-[15px] font-semibold text-slate-100 pt-1',
  3: 'text-sm font-semibold text-slate-100 pt-0.5',
  4: 'text-sm font-semibold text-slate-200',
};

/**
 * Renders LLM explanation Markdown (headings, bold/italic, inline code, lists, blockquotes,
 * horizontal rules, fenced code, and tables) while preserving exact backend `move_spans`
 * cross-highlighting chips and point references.
 */
export const MarkdownResponse: React.FC<Props> = ({ text, moveSpans, onHover }) => {
  const blocks = useMemo(() => parseMarkdownBlocks(text), [text]);

  return (
    <div className="space-y-2.5 text-sm leading-relaxed text-slate-200">
      {blocks.map((block, bi) => {
        const bk = `b${bi}`;
        switch (block.kind) {
          case 'heading': {
            const Tag = (`h${block.level}` as 'h1' | 'h2' | 'h3' | 'h4');
            return (
              <Tag key={bk} className={HEADING_CLASSES[block.level]}>
                {renderSlice(block.content, moveSpans, onHover, bk)}
              </Tag>
            );
          }
          case 'hr':
            return <hr key={bk} className="border-slate-800 my-2" />;
          case 'code':
            return (
              <pre
                key={bk}
                className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 font-mono text-xs text-slate-200 overflow-x-auto whitespace-pre"
              >
                <code>{renderTokenizedLeaf(block.content.text, block.content.offset, moveSpans, onHover, bk)}</code>
              </pre>
            );
          case 'blockquote':
            return (
              <blockquote
                key={bk}
                className="border-l-2 border-sky-600/70 pl-3 py-0.5 text-slate-300 space-y-1"
              >
                {block.lines.map((ln, li) => (
                  <p key={`${bk}-${li}`}>{renderSlice(ln, moveSpans, onHover, `${bk}-${li}`)}</p>
                ))}
              </blockquote>
            );
          case 'ul':
            return (
              <ul key={bk} className="list-disc pl-5 space-y-1">
                {block.items.map((item, li) => (
                  <li key={`${bk}-${li}`}>{renderSlice(item, moveSpans, onHover, `${bk}-${li}`)}</li>
                ))}
              </ul>
            );
          case 'ol':
            return (
              <ol key={bk} className="list-decimal pl-5 space-y-1">
                {block.items.map((item, li) => (
                  <li key={`${bk}-${li}`} value={Number(item.num) || undefined}>
                    {renderSlice(item.content, moveSpans, onHover, `${bk}-${li}`)}
                  </li>
                ))}
              </ol>
            );
          case 'table':
            return (
              <div key={bk} className="overflow-x-auto rounded-lg border border-slate-800">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="bg-slate-900/90 border-b border-slate-800 text-slate-300">
                      {block.headers.map((h, ci) => (
                        <th key={`${bk}-h${ci}`} className="py-1.5 px-2.5 font-semibold">
                          {renderSlice(h, moveSpans, onHover, `${bk}-h${ci}`)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {block.rows.map((row, ri) => (
                      <tr key={`${bk}-r${ri}`} className="border-b border-slate-800/70 last:border-0">
                        {row.map((cell, ci) => (
                          <td key={`${bk}-r${ri}-c${ci}`} className="py-1.5 px-2.5 text-slate-200 align-top">
                            {renderSlice(cell, moveSpans, onHover, `${bk}-r${ri}-c${ci}`)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
          case 'paragraph':
            return (
              <p key={bk} className="space-y-0">
                {block.lines.map((ln, li) => (
                  <React.Fragment key={`${bk}-${li}`}>
                    {li > 0 && <br />}
                    {renderSlice(ln, moveSpans, onHover, `${bk}-${li}`)}
                  </React.Fragment>
                ))}
              </p>
            );
        }
      })}
    </div>
  );
};
