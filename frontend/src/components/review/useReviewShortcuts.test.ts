import { describe, expect, it } from 'vitest';
import { isShortcutEvent } from './useReviewShortcuts';

const key = (overrides: Partial<Parameters<typeof isShortcutEvent>[0]> = {}) => ({
  target: { tagName: 'BODY' } as unknown as EventTarget,
  metaKey: false,
  ctrlKey: false,
  altKey: false,
  ...overrides,
});

describe('isShortcutEvent', () => {
  it('accepts a plain key press on the page', () => {
    expect(isShortcutEvent(key())).toBe(true);
    expect(isShortcutEvent(key({ target: null }))).toBe(true);
  });

  it.each(['metaKey', 'ctrlKey', 'altKey'] as const)('leaves browser shortcuts alone while %s is held', modifier => {
    // Cmd+F / Ctrl+F used to record a FAIL verdict on the active trace (NeonJudge-azw.1).
    expect(isShortcutEvent(key({ [modifier]: true }))).toBe(false);
  });

  it.each(['INPUT', 'TEXTAREA', 'SELECT'])('ignores typing in %s', tagName => {
    expect(isShortcutEvent(key({ target: { tagName } as unknown as EventTarget }))).toBe(false);
  });
});
