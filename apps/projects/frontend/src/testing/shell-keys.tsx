/** The shell's keys (lib/keys.ts), which the shell listens for: beside what a test draws, Esc closes what is open. */

import { useShellKeys } from '@/lib/keys';

export function ShellKeys() {
  useShellKeys(() => undefined);
  return null;
}
