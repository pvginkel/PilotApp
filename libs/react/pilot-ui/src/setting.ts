/**
 * A setting that a page goes by, as its theme and the size of its UI. Where it comes from is the page's to say:
 * what it keeps in the browser for whoever picks it there, or what it is told.
 */

import { useSyncExternalStore } from 'react';

export interface Setting<Value> {
  /** What it stands at. */
  read: () => Value;
  /** Calls `listener` at each change of it, and maybe of what its page keeps beside it; returns its removal. */
  onChange: (listener: () => void) => () => void;
}

/** One that a person picks on the page. */
export interface KeptSetting<Value> extends Setting<Value> {
  keep: (value: Value) => void;
}

/** Calls `changed` at each change of the setting itself, for as long as the page is open. */
export function followSetting<Value>(setting: Setting<Value>, changed: () => void): void {
  let value = setting.read();
  setting.onChange(() => {
    if (setting.read() === value) return;
    value = setting.read();
    changed();
  });
}

/** What a setting stands at, and the person's pick of another. */
export function useSetting<Value>(setting: KeptSetting<Value>): [Value, (value: Value) => void] {
  return [useSyncExternalStore(setting.onChange, setting.read), setting.keep];
}
