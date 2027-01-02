/** Whether a phone's keyboard is up (P-378 §7), by the word of the shell, whose window is the one that shrinks for it. */

import { useSyncExternalStore } from 'react';
import { frame } from '@/lib/frame';

export function useKeyboardUp(): boolean {
  const { read, onChange } = frame().keyboardUp;
  return useSyncExternalStore(onChange, read);
}
