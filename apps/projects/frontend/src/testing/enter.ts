/** What a person picked for Enter in the chats (use-enter-sends.ts), kept as the shell's page keeps it: by another page of the browser's, whose writes this one hears of. */

import type { EnterSetting } from '@/hooks/use-enter-sends';

/** Where Enter sends from now on; a setting left out was never picked. */
export function pickEnter(sends: Partial<Record<EnterSetting, boolean>>): void {
  const frame = document.body.appendChild(document.createElement('iframe'));
  frame.contentWindow!.localStorage.setItem('pilot.enter-sends', JSON.stringify(sends));
  frame.remove();
}
