/** What the shell tells a frame of one thing again and again, as whether it is shown, by what it told last. */

/** It fits what a page of pilot-ui's goes by, a `Setting`. */
export interface Told<Value> {
  read: () => Value;
  /** Calls `listener` at each change of it; returns its removal. */
  onChange: (listener: () => void) => () => void;
}

/** One that begins at what the shell's answer has, and `tell`, which takes what it tells from there. */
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
