import { describe, expect, it } from 'vitest';
import { createLatest } from './latest';

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (err: Error) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe('createLatest', () => {
  it('drops an older response that arrives after a newer one', async () => {
    const latest = createLatest();
    const shown: string[] = [];
    const slow = deferred<string>();
    const fast = deferred<string>();
    const first = latest.run(slow.promise, v => shown.push(v));
    const second = latest.run(fast.promise, v => shown.push(v));
    fast.resolve('new filter');
    await second;
    slow.resolve('old filter');
    await first;
    expect(shown).toEqual(['new filter']);
  });

  it('reports errors of the newest request only', async () => {
    const latest = createLatest();
    const old = deferred<string>();
    const current = deferred<string>();
    const first = latest.run(old.promise, () => {});
    const second = latest.run(current.promise, () => {});
    old.reject(new Error('stale'));
    current.reject(new Error('current'));
    await expect(first).resolves.toBeUndefined();
    await expect(second).rejects.toThrow('current');
  });

  it('applies nothing after close, and works again after open', async () => {
    const latest = createLatest();
    const shown: string[] = [];
    latest.close();
    await latest.run(Promise.resolve('unmounted'), v => shown.push(v));
    latest.open();
    await latest.run(Promise.resolve('mounted'), v => shown.push(v));
    expect(shown).toEqual(['mounted']);
  });
});
