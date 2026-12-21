/**
 * Guard for overlapping requests: only the newest one may apply its result. A response that arrives
 * after a newer request started, or after `close()`, is dropped together with its error.
 */
export function createLatest() {
  let ticket = 0;
  let open = true;
  return {
    open: () => {
      open = true;
    },
    close: () => {
      open = false;
    },
    run: async <T>(request: Promise<T>, apply: (value: T) => void): Promise<void> => {
      const mine = ++ticket;
      const isCurrent = () => open && mine === ticket;
      let value: T;
      try {
        value = await request;
      } catch (err) {
        if (isCurrent()) throw err;
        return;
      }
      if (isCurrent()) apply(value);
    },
  };
}
