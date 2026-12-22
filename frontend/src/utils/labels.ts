import type { BenchmarkSummary, ItemFraming } from '../types';

const PROMPT_MODES: Record<string, string> = {
  position_only: 'Position only',
  engine_grounded: 'Engine-grounded',
};

/** "structured_points" -> "Structured points", for ids that have no label of their own. */
export const humanize = (id: string): string => {
  const words = id.replace(/_/g, ' ').trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
};

export const promptModeLabel = (id: string): string => PROMPT_MODES[id] ?? humanize(id);

export const FRAMING_LABEL: Record<ItemFraming, string> = {
  contrast: 'Why the best move beats the alternative',
  single_best: 'Why the best move is correct',
};

/** Eval sets can share a name (loading a sample twice), so the number is always part of it. */
export const evalSetLabel = (b: Pick<BenchmarkSummary, 'id' | 'name' | 'item_count'>): string =>
  `#${b.id} ${b.name} · ${plural(b.item_count, 'position')}`;

export const plural = (n: number, noun: string): string => `${n.toLocaleString('en-US')} ${noun}${n === 1 ? '' : 's'}`;

/** "4-away / 2-away · Crawford", or "Money game". */
export const scoreLabel = (p: { match_length: number; away_player: number; away_opp: number; crawford?: boolean }): string =>
  p.match_length > 0 ? `${p.away_player}-away / ${p.away_opp}-away${p.crawford ? ' · Crawford' : ''}` : 'Money game';
