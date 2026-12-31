/** A setting that a test's page keeps in its memory, where an app's page keeps one in the browser. */

import type { KeptSetting } from '../src/setting';

export function keptInMemory<Value>(value: Value): KeptSetting<Value> {
  const listeners = new Set<() => void>();
  return {
    read: () => value,
    keep: (picked) => {
      value = picked;
      listeners.forEach((listener) => listener());
    },
    onChange: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}
