import React from 'react';
import type { HoverInspect, MoveSpan } from '../../types';
import { tokenizeBackgammonProse } from '../board/moveTokenParser';

/** Response text with a hover chip on every move and point reference (`moveSpans` are relative to `text`). */
export const ProseTokens: React.FC<{
  text: string;
  moveSpans: MoveSpan[];
  onHover: (inspect: HoverInspect | null) => void;
}> = ({ text, moveSpans, onHover }) =>
  tokenizeBackgammonProse(text, moveSpans).map((seg, i) => {
    const { inspect } = seg.kind === 'token' ? seg : { inspect: undefined };
    if (!inspect) return <React.Fragment key={i}>{seg.text}</React.Fragment>;
    return (
      <span
        key={i}
        onMouseEnter={() => onHover(inspect)}
        onMouseLeave={() => onHover(null)}
        className={`bg-token-chip ${inspect.type === 'illegal' ? 'illegal' : ''}`}
      >
        {seg.text}
      </span>
    );
  });
