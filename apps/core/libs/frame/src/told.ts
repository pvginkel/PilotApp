/** One thing that is told again and again, as the shell tells a frame whether it is shown, by what was told last. */

/** It fits what a page of pilot-ui's goes by, a `Setting`. */
export interface Told<Value> {
  read: () => Value;
  /** Calls `listener` at each change of it; returns its removal. */
  onChange: (listener: () => void) => () => void;
}

/** One that begins at `first`, and `tell`, which takes what is told from there. */
export function told<Value>(first: Value): Told<Value> & { tell: (value: Value) => void } {
  let last = first;
  const listeners = new Set<() => void>();
  return {
    read: () => last,
    onChange: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    tell: (value) => {
      if (value === last) return;
      last = value;
      listeners.forEach((listener) => listener());
    },
  };
}
